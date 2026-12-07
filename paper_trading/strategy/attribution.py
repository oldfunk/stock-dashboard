"""G3-1a：按策略归因（只读，当前归属近似）。

口径边界（必须显式）：
- 标的→策略取 `strategy_alloc_pos` 的**最近一次买入归属**；
  同一标的历史上换过策略时，早期成交不追溯；
- 成交只汇总买入/卖出金额、费用、净现金，不把未实现盈亏说成已实现收益；
- 当前持仓的浮动盈亏按成本口径单列；
- 找不到归属的标的进 `unassigned`，不猜、不填 0。
"""
from __future__ import annotations

import sqlite3
from typing import Optional


def _ro(path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def symbol_strategy_map(account_db) -> dict[str, str]:
    try:
        conn = _ro(account_db)
        try:
            rows = conn.execute(
                "SELECT symbol, strategy FROM strategy_alloc_pos").fetchall()
        finally:
            conn.close()
    except sqlite3.Error:
        return {}
    return {str(r["symbol"]): str(r["strategy"]) for r in rows
            if r["symbol"] and r["strategy"]}


def _num(v, default=0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def attribution_by_strategy(fills: list[dict], positions: list[dict],
                            mapping: Optional[dict[str, str]] = None) -> dict:
    mapping = mapping or {}
    by: dict[str, dict] = {}

    def _rec(name: str) -> dict:
        return by.setdefault(name, {
            "strategy": name, "buy_amount": 0.0, "sell_amount": 0.0,
            "fees": 0.0, "n_fills": 0, "symbols": set(),
            "positions": 0, "market_value": 0.0, "unrealized_pnl": 0.0,
        })

    for f in fills or []:
        sym = str(f.get("symbol") or "")
        # G3-1b：订单/成交自带 strategy 时优先用它；历史空值回退当前归属映射。
        name = str(f.get("strategy") or "") or mapping.get(sym, "unassigned")
        rec = _rec(name)
        amt = _num(f.get("price")) * _num(f.get("volume"))
        fees = sum(_num(f.get(k)) for k in
                   ("commission", "stamp_duty", "transfer_fee"))
        rec["fees"] += fees
        rec["n_fills"] += 1
        rec["symbols"].add(sym)
        if int(_num(f.get("direction"))) == 1:
            rec["buy_amount"] += amt
        else:
            rec["sell_amount"] += amt

    for p in positions or []:
        sym = str(p.get("symbol") or "")
        name = mapping.get(sym, "unassigned")
        rec = _rec(name)
        rec["positions"] += 1
        rec["symbols"].add(sym)
        rec["market_value"] += _num(p.get("market_value"))
        rec["unrealized_pnl"] += (
            (_num(p.get("current_price")) - _num(p.get("avg_cost")))
            * _num(p.get("total_volume")))

    items = []
    for name, rec in by.items():
        rec = dict(rec)
        rec["symbols"] = sorted(x for x in rec["symbols"] if x)
        rec["net_cash"] = round(rec["sell_amount"] - rec["buy_amount"]
                                - rec["fees"], 2)
        for k in ("buy_amount", "sell_amount", "fees", "market_value",
                  "unrealized_pnl"):
            rec[k] = round(rec[k], 2)
        items.append(rec)
    items.sort(key=lambda r: -(r["buy_amount"] + r["sell_amount"]
                               + r["market_value"]))
    return {
        "available": True,
        "items": items,
        "unassigned": next((x for x in items if x["strategy"] == "unassigned"),
                           None),
        "basis": ("成交优先用 orders/fills.strategy（G3-1b）；空值回退 "
                  "strategy_alloc_pos 最近一次买入归属；成交为现金口径，"
                  "持仓盈亏为成本口径"),
        "note": "只读；unassigned 表示该标的从未经过分配账本，不是 0 收益",
    }
