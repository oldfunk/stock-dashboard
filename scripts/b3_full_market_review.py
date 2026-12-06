#!/usr/bin/env python3
"""B3 全市场数据复核（只读，2026-12-06 S5）。

按代码前缀输出：snapshot / daily_close / 30 日内 K 线 / financial_summary /
行业覆盖（sector 或 sector_csrc）/ expected_no_kline。用于判断“缺口是源能力、
停牌退市还是策略问题”，不写库。

用法：
  python scripts/b3_full_market_review.py
  python scripts/b3_full_market_review.py --json
  python scripts/b3_full_market_review.py --strict
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DB = ROOT / "data" / "db" / "stock_dashboard.db"


def ro(path: Path):
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def run(db_path: Path = DB) -> dict:
    conn = ro(db_path)
    try:
        latest = conn.execute(
            "select max(trade_date) d from daily_close").fetchone()["d"]
        cutoff = (date.fromisoformat(latest)
                  - timedelta(days=30)).isoformat() if latest else None
        expected = set()
        try:
            expected = {r["code"] for r in conn.execute(
                "select code from expected_no_kline")}
        except sqlite3.Error:
            pass
        rows = []
        prefixes = [r["p"] for r in conn.execute(
            "select distinct substr(code,1,3) p from stock_snapshot "
            "where market='A' order by p")]
        for p in prefixes:
            total = conn.execute(
                "select count(*) n from stock_snapshot "
                "where market='A' and substr(code,1,3)=?", (p,)).fetchone()["n"]
            closes = conn.execute(
                "select count(distinct d.code) n from daily_close d "
                "join stock_snapshot s on s.code=d.code "
                "where d.trade_date=? and s.market='A' and substr(d.code,1,3)=?",
                (latest, p)).fetchone()["n"] if latest else 0
            fin = conn.execute(
                "select count(*) n from financial_summary f "
                "join stock_snapshot s on s.code=f.stock_code "
                "where s.market='A' and substr(f.stock_code,1,3)=?",
                (p,)).fetchone()["n"]
            sector = conn.execute(
                "select count(*) n from stock_snapshot where market='A' "
                "and substr(code,1,3)=? and ("
                "(sector is not null and trim(sector)<>'') or "
                "(sector_csrc is not null and trim(sector_csrc)<>''))",
                (p,)).fetchone()["n"]
            fresh = stale = no_kline = 0
            for r in conn.execute(
                    "select code,(select max(trade_date) from kline_daily k "
                    "where k.code=s.code) m from stock_snapshot s "
                    "where s.market='A' and substr(s.code,1,3)=?", (p,)):
                if r["m"] is None:
                    no_kline += 1
                elif cutoff and r["m"] >= cutoff:
                    fresh += 1
                else:
                    stale += 1
            exp = len([c for c in expected if c.startswith(p)])
            rows.append({"prefix": p, "total": total, "daily_close": closes,
                         "financial": fin, "sector": sector,
                         "kline_fresh": fresh, "kline_stale": stale,
                         "kline_none": no_kline, "expected_no_kline": exp})
    finally:
        conn.close()
    failures = []
    for r in rows:
        if r["total"] and r["daily_close"] < int(r["total"] * 0.98):
            failures.append(f"{r['prefix']}xxx daily_close "
                            f"{r['daily_close']}/{r['total']} < 98%")
        if r["total"] and r["financial"] < int(r["total"] * 0.98):
            failures.append(f"{r['prefix']}xxx financial "
                            f"{r['financial']}/{r['total']} < 98%")
    return {"latest": latest, "rows": rows, "failures": failures}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="B3 全市场数据复核（只读）")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args(argv)
    rep = run()
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print(f"# B3 全市场复核 latest={rep['latest']}")
        print("prefix total close fin sector fresh stale none expected")
        for r in rep["rows"]:
            print(f"{r['prefix']:>3} {r['total']:>5} {r['daily_close']:>5} "
                  f"{r['financial']:>5} {r['sector']:>5} {r['kline_fresh']:>5} "
                  f"{r['kline_stale']:>5} {r['kline_none']:>4} "
                  f"{r['expected_no_kline']:>3}")
        for f in rep["failures"]:
            print(f"x {f}")
        print("结论:", "FAIL" if rep["failures"] else "PASS")
    return 1 if (rep["failures"] and args.strict) else 0


if __name__ == "__main__":
    raise SystemExit(main())
