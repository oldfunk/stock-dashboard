"""G2-3a：撮合影子统计（只读）。

数据源只认 `op_log[action='matching:shadow']`；不读/不改订单与账本。
输出“本应拒”的笔数、按标的/来源/拒因分布，以及相对买入尝试的占比
（买入尝试 ≈ 买入订单 + 影子记录；影子发生在下单前，是近似口径）。
"""
from __future__ import annotations

import json
import sqlite3
from collections import Counter
from datetime import date, timedelta
from typing import Optional


def _rows(db, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def _loads(raw) -> dict:
    try:
        v = json.loads(raw or "{}")
        return v if isinstance(v, dict) else {}
    except (TypeError, ValueError):
        return {}


def _reason_key(reason: str) -> str:
    txt = str(reason or "").strip()
    if not txt:
        return "未记录"
    # “超当日成交量比例：...” → “超当日成交量比例”
    return txt.split("：", 1)[0][:40]


def summarize(account_db, *, days: int = 14,
              today: Optional[str] = None) -> dict:
    days = max(1, min(int(days or 14), 90))
    end = str(today or date.today().isoformat())[:10]
    start = (date.fromisoformat(end) - timedelta(days=days - 1)).isoformat()
    rows = _rows(
        account_db,
        "SELECT timestamp, params, result FROM op_log"
        " WHERE action = 'matching:shadow'"
        " AND substr(timestamp, 1, 10) BETWEEN ? AND ?"
        " ORDER BY id", (start, end))
    try:
        buy_orders = int(_rows(
            account_db,
            "SELECT COUNT(*) AS n FROM orders WHERE direction = 1"
            " AND substr(created_at, 1, 10) BETWEEN ? AND ?",
            (start, end))[0]["n"])
    except sqlite3.Error:
        buy_orders = 0

    by_day: Counter = Counter()
    by_symbol: Counter = Counter()
    by_source: Counter = Counter()
    by_reason: Counter = Counter()
    total = 0
    for r in rows:
        p = _loads(r["params"])
        res = _loads(r["result"])
        total += 1
        by_day[str(r["timestamp"])[:10]] += 1
        by_symbol[str(p.get("symbol") or "?")] += 1
        by_source[str(p.get("source") or "?")] += 1
        by_reason[_reason_key(res.get("reason"))] += 1

    def _items(c: Counter) -> list[dict]:
        return [{"key": k, "n": int(v)} for k, v in sorted(
            c.items(), key=lambda kv: (-kv[1], kv[0]))]

    attempts = int(buy_orders) + int(total)
    return {
        "ok": True,
        "period": {"start": start, "end": end, "days": days},
        "source": "op_log[matching:shadow]",
        "total": int(total),
        "buy_orders": int(buy_orders),
        "buy_attempts_approx": attempts,
        "share_of_buy_attempts": (round(total / attempts, 6)
                                  if attempts else 0.0),
        "by_day": _items(by_day),
        "by_symbol": _items(by_symbol),
        "by_source": _items(by_source),
        "by_reason": _items(by_reason),
        "latest": (str(rows[-1]["timestamp"]) if rows else None),
        "note": ("只统计“按影子率本应拒”的买入，不实际拒单；"
                 "占比分母 = 买入订单 + 影子记录（近似，不宣称精确）。"),
    }
