"""卖出切片（G2-7）：大额清仓按 ADV 参与率拆成子单，跨 tick 执行。

只做“怎么卖”，不做“该不该卖”；止损/清仓优先，切片是为了降低冲击成本，
不是拒绝卖出。默认 `participation<=0` 时返回整单（兼容旧行为）。
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Optional


def average_volume(bars: Optional[list], n: int = 20) -> float:
    """最近 n 根日线的平均成交量；缺量返回 0（调用方视为“不切片”）。"""
    if not bars:
        return 0.0
    vals = []
    for b in bars[-max(1, int(n)):]:
        try:
            v = float(getattr(b, "volume", 0) or 0)
        except (TypeError, ValueError):
            v = 0.0
        if v > 0:
            vals.append(v)
    return sum(vals) / len(vals) if vals else 0.0


def sell_slice_plan(total_volume: int, adv: float, participation: float,
                    lot: int = 100, interval_min: int = 5) -> list[tuple[int, int]]:
    """返回 `[(child_volume, offset_minutes), ...]`，子单量合计 = 整手后的总量。

    - `participation<=0` / `adv<=0`：不切片，返回 `[(total, 0)]`；
    - 每片子单上限 = `ADV × participation`（按整手向下取整，至少 1 手）；
    - 子单尽量均分，最后一片吃余数；offset 从 0 开始按 interval 递增。
    """
    total = int(total_volume or 0)
    if lot <= 0:
        lot = 100
    total = (total // lot) * lot
    if total <= 0:
        return []
    try:
        rate = float(participation or 0.0)
        avg = float(adv or 0.0)
    except (TypeError, ValueError):
        return [(total, 0)]
    if rate <= 0 or avg <= 0:
        return [(total, 0)]
    cap = int(avg * rate / lot) * lot
    if cap < lot:
        cap = lot
    if total <= cap:
        return [(total, 0)]
    n = max(1, int(math.ceil(total / cap)))
    base = max(lot, (total // n // lot) * lot)
    out: list[tuple[int, int]] = []
    remaining = total
    step = max(1, int(interval_min or 1))
    for i in range(n):
        if i == n - 1:
            vol = remaining
        else:
            vol = min(cap, base)
            # 保证后面至少每片一手
            vol = min(vol, remaining - lot * (n - i - 1))
            vol = max(lot, (vol // lot) * lot)
        if vol <= 0:
            continue
        out.append((int(vol), i * step))
        remaining -= vol
        if remaining <= 0:
            break
    if remaining > 0:
        # 数学上不应发生；兜底并入最后一片，绝不丢量
        last_v, last_off = out[-1]
        out[-1] = (last_v + remaining, last_off)
    return out


def enqueue_sell_plan(db_path, symbol: str, volume: int, adv: float,
                      participation: float, base_time: str,
                      interval_min: int = 5, rule_ref: str = "",
                      detail: Optional[dict] = None) -> list[dict]:
    """按切片计划把卖出子单写入 rq_intents，返回子单元数据。

    `participation<=0` 或量不超参与率时，仍只是一条普通意图（dedupe=True）。
    """
    from paper_trading.integration.rq_engine.queue import enqueue

    plan = sell_slice_plan(volume, adv, participation,
                           interval_min=interval_min)
    if not plan:
        return []
    base = datetime.fromisoformat(str(base_time))
    out: list[dict] = []
    for i, (child, offset) in enumerate(plan, 1):
        nb = (base + timedelta(minutes=offset)).isoformat(timespec="seconds")
        biz = enqueue(db_path, symbol, "sell", child, rule_ref=rule_ref,
                      detail={**(detail or {}),
                              "slice": f"{i}/{len(plan)}" if len(plan) > 1 else "",
                              "parent_volume": int(volume)},
                      not_before=nb if len(plan) > 1 else None,
                      dedupe=(len(plan) == 1))
        out.append({"volume": int(child), "offset_min": int(offset),
                    "biz_id": biz})
    return out
