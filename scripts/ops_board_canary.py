#!/usr/bin/env python3
"""板块级数据金丝雀（只读，2026-12-05）。

每个板块取一只活跃样本，检查：
- stock_snapshot 存在；
- daily_close 在最近交易日有收盘价；
- kline_daily 末根不超过 30 日（停牌/退市另由 allowlist/报告处理）；
- financial_summary 存在；
- sector 非空（缺失只 WARN，不插值）；
- 最近一轮 run_log completed、screening 20、daily_close 覆盖 >=98%。

用法：
  python scripts/ops_board_canary.py
  python scripts/ops_board_canary.py --json
  python scripts/ops_board_canary.py --strict   # 硬失败 exit 1
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "db" / "stock_dashboard.db"

SAMPLES = {
    "SH": "600519",
    "SZ": "000001",
    "GEM": "300750",
    "STAR": "688981",
    "BJ": "920156",
}


def board_of(code: str) -> str:
    c = str(code)
    if c.startswith(("920", "83", "87", "43")):
        return "BJ"
    if c.startswith("688"):
        return "STAR"
    if c.startswith(("300", "301")):
        return "GEM"
    if c.startswith(("600", "601", "603", "605")):
        return "SH"
    return "SZ"


def ro(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def check_code(conn, code: str, latest_trade: str,
               expected: dict | None = None) -> dict:
    expected = expected or {}
    row = conn.execute(
        "select code,name,sector from stock_snapshot "
        "where code=? and market='A'", (code,)).fetchone()
    item = {"code": code, "board": board_of(code),
            "name": row["name"] if row else None,
            "daily_close": None, "kline_last": None,
            "kline_stale": None, "financial": False,
            "sector": None, "failures": [], "warnings": []}
    if not row:
        item["failures"].append("snapshot 不存在")
        return item
    item["sector"] = row["sector"]
    dc = conn.execute(
        "select close from daily_close where code=? and trade_date=?",
        (code, latest_trade)).fetchone()
    item["daily_close"] = dc["close"] if dc else None
    if dc is None or dc["close"] is None:
        item["failures"].append(f"{latest_trade} 无 daily_close")
    k = conn.execute(
        "select max(trade_date) d from kline_daily where code=?",
        (code,)).fetchone()
    item["kline_last"] = k["d"] if k else None
    exp = expected.get(code)
    if item["kline_last"]:
        cutoff = (date.fromisoformat(latest_trade)
                  - timedelta(days=30)).isoformat()
        item["kline_stale"] = item["kline_last"] < cutoff
        if item["kline_stale"]:
            if exp:
                item["warnings"].append(
                    f"expected_no_kline（{exp.get('reason')}）")
            else:
                item["warnings"].append(f"kline 末根 {item['kline_last']} >30 日")
    elif exp:
        item["warnings"].append(f"expected_no_kline（{exp.get('reason')}）")
    else:
        item["warnings"].append("无 kline_daily")
    fin = conn.execute(
        "select 1 from financial_summary where stock_code=?", (code,)).fetchone()
    item["financial"] = bool(fin)
    if not fin:
        item["failures"].append("financial_summary 缺失")
    if not item["sector"]:
        item["warnings"].append("sector 为空（源覆盖缺口）")
    return item


def check_pipeline(conn, latest_trade: str) -> dict:
    total = conn.execute(
        "select count(*) n from stock_snapshot where market='A'").fetchone()["n"]
    close_n = conn.execute(
        "select count(distinct code) n from daily_close where trade_date=?",
        (latest_trade,)).fetchone()["n"]
    # 12-05 00:00 的 `*_review` 批次也会 completed 但 total_stocks=0、
    # screened_count=5；金丝雀必须取最近一轮**全市场流水线**。
    run = conn.execute(
        "select run_id,status,screened_count,total_stocks from run_log "
        "where status='completed' and total_stocks>0 "
        "order by id desc limit 1").fetchone()
    screening = 0
    if run:
        screening = conn.execute(
            "select count(*) n from screening_result where run_id=?",
            (run["run_id"],)).fetchone()["n"]
    failures = []
    if not run:
        failures.append("无 completed run_log")
    elif int(run["screened_count"] or 0) != 20:
        failures.append(f"screening {run['screened_count']} != 20")
    if total and close_n < int(total * 0.98):
        failures.append(f"daily_close {close_n}/{total} < 98%")
    return {"latest_trade": latest_trade, "snapshot_total": total,
            "daily_close": close_n, "run_id": run["run_id"] if run else None,
            "screening": screening, "failures": failures}


def run(db_path: Path = DB, samples: dict | None = None,
        expected: dict | None = None) -> dict:
    samples = samples or SAMPLES
    expected = expected or {}
    conn = ro(db_path)
    try:
        latest = conn.execute(
            "select max(trade_date) d from daily_close").fetchone()["d"]
        if not latest:
            return {"generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "latest_trade": None, "boards": [],
                    "pipeline": {"failures": ["daily_close 为空"]},
                    "failures": ["daily_close 为空"], "warnings": []}
        boards = [check_code(conn, code, latest, expected)
                  for code in samples.values()]
        pipeline = check_pipeline(conn, latest)
    finally:
        conn.close()
    failures = [f"{b['board']}({b['code']}): {x}" for b in boards
                for x in b["failures"]] + list(pipeline.get("failures") or [])
    warnings = [f"{b['board']}({b['code']}): {x}" for b in boards
                for x in b["warnings"]]
    return {"generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "latest_trade": latest, "boards": boards, "pipeline": pipeline,
            "failures": failures, "warnings": warnings}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="板块级数据金丝雀（只读）")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args(argv)
    expected = {}
    try:
        from src.data_gaps import load_expected_no_kline
        expected = load_expected_no_kline()
    except Exception:
        pass
    report = run(expected=expected)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"# 板块金丝雀 {report['generated_at']} latest={report['latest_trade']}")
        for b in report["boards"]:
            print(f"- {b['board']} {b['code']} {b['name']}: "
                  f"close={b['daily_close']} kline={b['kline_last']} "
                  f"fin={b['financial']} sector={b['sector']}")
        p = report["pipeline"]
        print(f"- pipeline run={p.get('run_id')} screening={p.get('screening')} "
              f"daily_close={p.get('daily_close')}/{p.get('snapshot_total')}")
        for w in report["warnings"]:
            print(f"! {w}")
        for f in report["failures"]:
            print(f"x {f}")
        print("结论:", "FAIL" if report["failures"] else "PASS")
    return 1 if (report["failures"] and args.strict) else 0


if __name__ == "__main__":
    raise SystemExit(main())
