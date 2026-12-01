"""回测 parity 比较（纯函数，tools/CLI/shadow 共用）。

口径：
- 成交：日期/方向/股数必须一致；
- 价格：|diff| ≤ 0.0101（rqalpha 集合竞价不叠加固定滑点）；
- NAV：≤ max(1 元, 0.01% × 初始资金, 总成交股数 × 0.01)；
- 未解释差异 = 0 才 `ok`。
"""
from __future__ import annotations

from typing import Any


def trade_key(t: dict) -> tuple:
    return (str(t.get("day")), str(t.get("symbol")), str(t.get("side")),
            int(t.get("volume") or 0))


def compare_backtests(legacy: Any, rq: Any, *,
                      initial_cash: float,
                      price_tol: float = 0.0101) -> dict:
    lt = [trade_key(t) for t in legacy.trades]
    rt = [trade_key(t) for t in rq.trades]
    rset, lset = set(rt), set(lt)
    only_legacy = [k for k in lt if k not in rset]
    only_rq = [k for k in rt if k not in lset]

    # 同一 key 的价格比较（重复 key 用列表逐个弹）
    by_key: dict[tuple, list[dict]] = {}
    for t in rq.trades:
        by_key.setdefault(trade_key(t), []).append(t)
    price_mismatch = []
    for t in legacy.trades:
        k = trade_key(t)
        cand = by_key.get(k)
        if not cand:
            continue
        other = cand.pop(0)
        d = round(float(t.get("price") or 0) - float(other.get("price") or 0), 4)
        if abs(d) > 0.0001:
            price_mismatch.append({"key": k, "legacy": t.get("price"),
                                   "rqalpha": other.get("price"), "diff": d})

    nav_diff = 0.0
    for a, b in zip(legacy.equity_curve, rq.equity_curve):
        nav_diff = max(nav_diff,
                       abs(float(a.get("equity") or 0)
                           - float(b.get("equity") or 0)))
    slip_tol = sum(int(t.get("volume") or 0) for t in legacy.trades) * 0.01
    nav_tol = max(1.0, float(initial_cash) * 0.0001, slip_tol)
    ok = (not only_legacy and not only_rq
          and nav_diff <= nav_tol
          and all(abs(x["diff"]) <= price_tol for x in price_mismatch))
    return {
        "ok": bool(ok),
        "max_nav_abs": round(nav_diff, 2),
        "nav_tolerance": round(nav_tol, 2),
        "slippage_tolerance": round(slip_tol, 2),
        "price_mismatch": price_mismatch,
        "trade_count_legacy": len(lt),
        "trade_count_rqalpha": len(rt),
        "only_legacy": only_legacy,
        "only_rqalpha": only_rq,
        "explained": ("rqalpha 集合竞价成交价=open，不再叠加固定滑点；"
                      "legacy 在 open 上 ±0.01。价格差 ≤0.01 视为已解释"),
    }
