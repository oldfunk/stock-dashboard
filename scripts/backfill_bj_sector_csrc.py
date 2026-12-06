#!/usr/bin/env python3
"""回填北交所 sector_csrc（CNInfo/CSRC 大类，2026-12-06 S3）。

只填 `sector IS NULL` 且 `sector_csrc IS NULL` 的 920xxx；不覆盖 S8/SW `sector`。
用法：
  python scripts/backfill_bj_sector_csrc.py --dry-run
  python scripts/backfill_bj_sector_csrc.py --limit 20 --sleep 0.3
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.collector.cninfo_sector import fetch_cninfo_sector  # noqa: E402
from src.models.database import StockSnapshotDAO, db_conn, init_database  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="回填北交所 sector_csrc")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--sleep", type=float, default=0.3)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    init_database()
    with db_conn() as conn:
        codes = [r["code"] for r in conn.execute(
            "SELECT code FROM stock_snapshot WHERE market='A' "
            "AND code LIKE '920%' AND (sector IS NULL OR TRIM(sector)='') "
            "AND (sector_csrc IS NULL OR TRIM(sector_csrc)='') "
            "ORDER BY code")]
    if args.limit:
        codes = codes[:args.limit]
    print({"targets": len(codes), "dry_run": args.dry_run})
    if args.dry_run:
        return 0
    dao = StockSnapshotDAO()
    ok = empty = err = 0
    for i, code in enumerate(codes, 1):
        try:
            row = fetch_cninfo_sector(code)
            if row:
                dao.backfill_sector_csrc([row])
                ok += 1
            else:
                empty += 1
        except Exception as e:  # noqa: BLE001
            err += 1
            print(f"ERR {code}: {type(e).__name__}: {str(e)[:100]}")
        if i % 25 == 0:
            print({"progress": i, "total": len(codes), "ok": ok,
                   "empty": empty, "err": err})
        time.sleep(max(0.0, args.sleep))
    print({"done": ok, "empty": empty, "err": err, "targets": len(codes)})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
