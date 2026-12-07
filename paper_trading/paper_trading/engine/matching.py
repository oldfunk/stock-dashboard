"""撮合细化 v1：成交量参与率 + 一字板/涨跌停排队近似（纯函数）。

设计见 `docs/matching-refinement.md`。**默认关闭**：
- `max_volume_participation=0.0` 时完全保持旧行为（全额成交）；
- 只有显式配置 >0 才生效；卖出永不因成交量比例被拦；
- 缺失参考量/参考价时 fail-closed（拒买/拒卖），不拿“未知”当“无限量”；
- `max_volume_participation_shadow` 只记录“按该比例本应拒”的买入，不实际拒
  （G2-3 影子统计）。

rqalpha 执行路径不调用本模块（框架自己处理撮合），避免双重限制。
"""
from __future__ import annotations

from typing import Optional

#: A 股价格最小变动（元）
TICK = 0.01
#: 一字板判定的价格容差（与回测旧口径一致）
_LOCK_EPS = 0.005


def validate_rate(rate, name: str = "max_volume_participation") -> float:
    """校验成交量参与率：0 表示关闭，必须 [0, 1)。非法配置直接抛错。

    `name` 只影响报错文案（影子率用 `max_volume_participation_shadow`）。
    """
    try:
        value = float(rate or 0.0)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} 必须是数字，收到 {rate!r}") from exc
    if not (0.0 <= value < 1.0):
        raise ValueError(f"{name} 必须在 [0, 1) 内，收到 {value!r}")
    return value


def limit_pct_for(symbol: str, is_st: bool = False) -> float:
    """涨跌停幅度：科创 688/创业 300=20%，北交所 8/4=30%，其余 10%。

    ST 按当前简化仍 10%（真实 5%，文档已标注，不在 v1 改动）。
    """
    if str(symbol).startswith(("688", "300")):
        return 0.20
    if str(symbol).startswith(("8", "4")):
        return 0.30
    return 0.10


def check_buy_volume(volume: int, ref_volume: Optional[int],
                     rate: float) -> Optional[str]:
    """买入成交量参与率检查；返回拒因或 None（通过）。

    `rate<=0` 关闭；`ref_volume` 缺失/<=0 时 fail-closed。
    允许量按 100 股整手向下取整。
    """
    rate = float(rate or 0.0)
    if rate <= 0:
        return None
    try:
        ref = int(ref_volume or 0)
    except (TypeError, ValueError):
        ref = 0
    if ref <= 0:
        return "无当日成交量参考，拒绝买入（fail-closed）"
    allowed = int(ref * rate / 100) * 100
    if int(volume) > allowed:
        return (f"超当日成交量比例：委托 {int(volume)} 股 > "
                f"可成交上限 {allowed} 股（当日量 {ref} × {rate:.0%}）")
    return None


def shadow_buy_volume(volume: int, ref_volume: Optional[int],
                      rate: float) -> Optional[dict]:
    """影子统计：按 `rate` 判定“本应拒”，返回记录或 None（**不实际拒**）。

    G2-3：正式参与率仍为 0 时，用影子率（建议 0.05）在真实路径旁观察
    “如果启用会被拦掉多少单”。判定复用 `check_buy_volume`，保证影子口径
    与正式启用后的口径完全一致。
    """
    why = check_buy_volume(volume, ref_volume, rate)
    if why is None:
        return None
    try:
        ref = int(ref_volume or 0)
    except (TypeError, ValueError):
        ref = 0
    allowed = int(ref * float(rate) / 100) * 100 if ref > 0 else 0
    return {
        "would_reject": True,
        "volume": int(volume),
        "ref_volume": ref if ref > 0 else None,
        "rate": float(rate),
        "allowed": allowed,
        "reason": why,
    }


def locked_limit_reason(direction: int, limit_price: Optional[float],
                        ref_close: Optional[float],
                        prev_close: Optional[float],
                        symbol: str) -> Optional[str]:
    """一字板/涨跌停排队近似；返回拒因或 None。

    - 买入：限价在涨停价、且参考收盘仍在涨停 ⇒ 保守拒买；
    - 卖出：限价在跌停价、且参考收盘仍在跌停 ⇒ 保守拒卖。
    """
    try:
        px = float(limit_price or 0.0)
        close = float(ref_close or 0.0)
        prev = float(prev_close or 0.0)
    except (TypeError, ValueError):
        return None
    if px <= 0 or close <= 0 or prev <= 0:
        return None
    pct = limit_pct_for(symbol)
    up = prev * (1 + pct)
    dn = prev * (1 - pct)
    if int(direction) == 1 and px >= up - _LOCK_EPS:
        if close >= up - _LOCK_EPS:
            return (f"涨停价且收盘仍在涨停（{up:.2f}），排队不确定，保守拒买")
        return None
    if int(direction) == -1 and px <= dn + _LOCK_EPS:
        if close <= dn + _LOCK_EPS:
            return (f"跌停价且收盘仍在跌停（{dn:.2f}），排队不确定，保守拒卖")
        return None
    return None
