"""影子价值组合（只读研究）：按母项目 BUY/AVOID 信号做“如果买了会怎样”。

- 信号在收盘后产生，下一交易日开盘执行（无未来函数）；
- 买入：母 signal=BUY；`entry_filter=zone` 时要求现价在母 buy_zone 内；
- 卖出：母同一标的出现 AVOID，或持有超过 hold_days 个交易日；
- T+1 不影响本模拟（最短持有 >1 天）；费用按账本口径；
- 只用于研究，不写账本、不生成订单、不改变 :8081 执行。
"""
from __future__ import annotations

import json
import math
from datetime import date, timedelta
from statistics import mean
from typing import Any, Iterable, Optional


def _num(v: Any) -> Optional[float]:
    if v is None or v == "":
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


from paper_trading.models import TradingConfig
from paper_trading.utils.fees import buy_cost, sell_cost


def _trade(raw: Any) -> dict:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            obj = json.loads(raw)
            return obj if isinstance(obj, dict) else {}
        except ValueError:
            return {}
    return {}


def _zone(text: Any) -> tuple[Optional[float], Optional[float]]:
    import re
    s = str(text or "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*[-~—－至]\s*(\d+(?:\.\d+)?)", s)
    if m:
        a, b = float(m.group(1)), float(m.group(2))
        return min(a, b), max(a, b)
    m = re.search(r"(?:低于|小于|不超过|≤|<)\s*(\d+(?:\.\d+)?)", s)
    if m:
        return None, float(m.group(1))
    m = re.search(r"(?:高于|大于|不低于|≥|>)\s*(\d+(?:\.\d+)?)", s)
    if m:
        return float(m.group(1)), None
    return None, None


def _panel(block: dict) -> dict:
    out = {}
    for code, rows in (block.get("data") or {}).items():
        out[str(code)] = {str(r.get("date"))[:10]:
                          {"open": _num(r.get("open")),
                           "close": _num(r.get("close"))}
                          for r in rows or [] if r.get("date")}
    return out


def _bench(block: dict) -> dict:
    return {str(r.get("date"))[:10]: _num(r.get("close"))
            for r in (block.get("data") or []) if r.get("date")}


def _max_dd(vals: list[float]) -> float:
    peak = vals[0] if vals else 0.0
    dd = 0.0
    for v in vals:
        peak = max(peak, v)
        if peak:
            dd = min(dd, v / peak - 1)
    return round(dd * 100, 2)


def simulate_shadow(*, screening_rows: list[dict], panel_block: dict,
                    bench_block: dict, initial_cash: float = 100000.0,
                    max_positions: int = 5, max_weight: float = 0.2,
                    hold_days: int = 120, entry_filter: str = "zone",
                    min_ticket: float = 5000.0,
                    slippage_fixed: float = 0.01,
                    fee_cfg: Optional[TradingConfig] = None) -> dict:
    panel = _panel(panel_block)
    bench = _bench(bench_block)
    fee_cfg = fee_cfg or TradingConfig()
    dates = sorted({d for m in panel.values() for d in m})
    if not dates or not bench:
        return {"available": False, "reason": "价格/基准为空"}
    date_idx = {d: i for i, d in enumerate(dates)}
    rows_by_day: dict[str, list[dict]] = {}
    for r in screening_rows:
        day = str(r.get("run_date") or "")[:10]
        if day:
            rows_by_day.setdefault(day, []).append(r)
    cash = float(initial_cash)
    positions: dict[str, dict] = {}
    trades: list[dict] = []
    nav_curve: list[dict] = []
    closed: list[float] = []
    last_close: dict[str, float] = {}

    def _mark(day: str) -> float:
        nonlocal cash
        mv = 0.0
        for code, p in positions.items():
            px = (panel.get(code, {}).get(day) or {}).get("close")
            if px is None:
                px = last_close.get(code, 0.0)
            if px:
                last_close[code] = px
            mv += p["shares"] * (px or 0.0)
        return cash + mv

    def _next_idx(day: str) -> Optional[int]:
        for i, d in enumerate(dates):
            if d > day:
                return i
        return None

    def _sell(code: str, day: str, px: float, why: str) -> None:
        nonlocal cash
        p = positions.pop(code, None)
        if not p:
            return
        # 滑点必须双边计：只加买入滑点会系统性高估影子收益。
        px = max(0.01, float(px) - slippage_fixed)
        amount = p["shares"] * px
        commission, stamp, transfer = sell_cost(fee_cfg, amount)
        fee = round(commission + stamp + transfer, 2)
        cash += amount - fee
        pnl = amount - fee - p["cost"]
        closed.append(pnl)
        trades.append({"date": day, "code": code, "side": "sell",
                       "shares": p["shares"], "price": round(px, 2),
                       "fees": fee, "why": why, "pnl": round(pnl, 2)})

    def _buy(code: str, day: str, px: float, budget: float) -> None:
        nonlocal cash
        px = px + slippage_fixed
        shares = int(budget / px / 100) * 100
        if shares <= 0:
            return
        amount = shares * px
        commission, transfer = buy_cost(fee_cfg, amount)
        fee = round(commission + transfer, 2)
        if amount + fee > cash:
            shares = int((cash - fee) / px / 100) * 100
            if shares <= 0:
                return
            amount = shares * px
            commission, transfer = buy_cost(fee_cfg, amount)
            fee = round(commission + transfer, 2)
        cash -= amount + fee
        positions[code] = {"shares": shares, "cost": amount + fee,
                           "entry": day, "entry_idx": date_idx.get(day, 0)}
        last_close[code] = px
        trades.append({"date": day, "code": code, "side": "buy",
                       "shares": shares, "price": round(px, 2),
                       "fees": fee, "why": "母BUY"})

    # 从第一个有信号的日期开始；首个可交易日执行
    start = min(rows_by_day) if rows_by_day else dates[0]
    for i, day in enumerate(dates):
        if day < start:
            continue
        # 1) 当日开盘执行上一信号日挂起的买卖（简化：按日处理）
        # 本函数在下方“信号日”直接按下一交易日执行，避免重复。
        # 2) 收盘 mark
        nav = _mark(day)
        nav_curve.append({"date": day, "nav": round(nav, 2), "cash": round(cash, 2)})
        # 3) 收盘后处理当天信号，下一交易日开盘执行
        if day not in rows_by_day:
            continue
        nxt = _next_idx(day)
        if nxt is None:
            continue
        nd = dates[nxt]
        offers = rows_by_day[day]
        # exits first
        for r in offers:
            code = str(r.get("code") or "")
            t = _trade(r.get("ai_trade_strategy"))
            sig = str(t.get("signal") or "").upper()
            if code in positions and sig == "AVOID":
                px = (panel.get(code, {}).get(nd) or {}).get("open")
                if px:
                    _sell(code, nd, px, "母AVOID")
        # time exits
        for code in list(positions):
            p = positions[code]
            if date_idx.get(nd, 0) - p["entry_idx"] >= hold_days:
                px = (panel.get(code, {}).get(nd) or {}).get("open")
                if px:
                    _sell(code, nd, px, f"持有{hold_days}日")
        # entries
        buys = []
        for r in offers:
            code = str(r.get("code") or "")
            t = _trade(r.get("ai_trade_strategy"))
            if str(t.get("signal") or "").upper() != "BUY" or code in positions:
                continue
            px = (panel.get(code, {}).get(nd) or {}).get("open")
            if not px:
                continue
            if entry_filter == "zone":
                lo, hi = _zone(t.get("buy_zone"))
                if not (lo is not None or hi is not None):
                    continue
                if (lo is not None and px < lo) or (hi is not None and px > hi):
                    continue
            buys.append((code, px, _num(r.get("score")) or 0.0))
        slots = max(0, int(max_positions) - len(positions))
        for code, px, _score in buys[:slots]:
            target = max(0.0, min(max_weight, 1.0 / max(1, max_positions)) * (cash + sum(
                positions[c]["shares"] * (panel.get(c, {}).get(nd) or {}).get("close", 0)
                for c in positions)))
            if target < min_ticket:
                target = min_ticket
            if target > cash:
                target = cash
            _buy(code, nd, px, target)

    final = nav_curve[-1]["nav"] if nav_curve else initial_cash
    start_day = nav_curve[0]["date"] if nav_curve else dates[0]
    end_day = nav_curve[-1]["date"] if nav_curve else dates[-1]
    b0 = bench.get(start_day)
    b1 = bench.get(end_day)
    bench_ret = (b1 / b0 - 1) if b0 and b1 else None
    # 等权池子基准：所有出现在筛选历史里的 code，首日收盘等权买入持有到末日
    pool_codes = sorted({str(r.get("code") or "") for r in screening_rows
                         if r.get("code")})
    pool_rets = []
    for code in pool_codes:
        a = (panel.get(code, {}).get(start_day) or {}).get("close")
        z = (panel.get(code, {}).get(end_day) or {}).get("close")
        if a and z:
            pool_rets.append(z / a - 1)
    pool_ret = mean(pool_rets) if pool_rets else None
    return {
        "available": True,
        "period": {"start": start_day, "end": end_day},
        "initial_cash": round(initial_cash, 2),
        "final_nav": round(final, 2),
        "return_pct": round((final / initial_cash - 1) * 100, 2),
        "benchmark_return_pct": round(bench_ret * 100, 2) if bench_ret is not None else None,
        "excess_pct": round(((final / initial_cash - 1) - bench_ret) * 100, 2)
        if bench_ret is not None else None,
        "pool_equal_weight_return_pct": round(pool_ret * 100, 2)
        if pool_ret is not None else None,
        "pool_excess_pct": round(((final / initial_cash - 1) - pool_ret) * 100, 2)
        if pool_ret is not None else None,
        "max_drawdown_pct": _max_dd([x["nav"] for x in nav_curve]),
        "n_trades": len(trades),
        "n_closed": len(closed),
        "win_rate": round(sum(1 for x in closed if x > 0) / len(closed), 3)
        if closed else None,
        "trades": trades[-40:],
        "nav_curve": nav_curve,
        "config": {"max_positions": max_positions, "max_weight": max_weight,
                   "hold_days": hold_days, "entry_filter": entry_filter,
                   "min_ticket": min_ticket, "slippage_fixed": slippage_fixed},
        "note": "影子组合研究；不写账本、不下单；费用按佣金/印花税/过户费，滑点固定",
    }


def build_shadow_value(*, since: str = "2026-07-01",
                       initial_cash: float = 100000.0,
                       max_positions: int = 5,
                       hold_days: int = 120,
                       entry_filter: str = "zone",
                       benchmark: str = "sh000300",
                       fee_cfg: Optional[TradingConfig] = None,
                       mother=None) -> dict:
    try:
        if mother is None:
            from paper_trading.integration import mother as mother
        hist = mother.screening_history(since=since)
        if not hist.get("available"):
            return {"available": False, "reason": hist.get("note") or "无筛选历史"}
        rows = (hist.get("data") or {}).get("rows") or []
        codes = sorted({str(r.get("code") or "").zfill(6) for r in rows if r.get("code")})
        start = str(since)[:10]
        end = (date.today() + timedelta(days=1)).isoformat()
        panel = mother.price_panel(codes, start, end)
        bench = mother.benchmark_bars(benchmark, start, end)
    except Exception as exc:                    # noqa: BLE001
        return {"available": False, "reason": f"{type(exc).__name__}: {exc}"}
    out = simulate_shadow(
        screening_rows=rows, panel_block=panel, bench_block=bench,
        initial_cash=initial_cash, max_positions=max_positions,
        hold_days=hold_days, entry_filter=entry_filter,
        fee_cfg=fee_cfg)
    out["source"] = "mother:screening_result+kline_daily+benchmark_daily"
    out["benchmark"] = benchmark
    return out
