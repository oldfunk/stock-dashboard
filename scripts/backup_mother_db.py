#!/usr/bin/env python3
"""母库 SQLite 备份 + 完整性校验 + 保留轮转（2026-12-07）。

只读源库，用 sqlite3 backup API 复制；复制后 PRAGMA integrity_check。
默认输出 backups/mother/stock_dashboard.YYYYMMDDTHHMMSS.db，保留 14 份。

用法：
  python scripts/backup_mother_db.py
  python scripts/backup_mother_db.py --dry-run
  python scripts/backup_mother_db.py --keep 7 --out-dir backups/mother
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "db" / "stock_dashboard.db"
DEFAULT_OUT = ROOT / "backups" / "mother"


def backup_db(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    s = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    d = sqlite3.connect(dst)
    try:
        s.backup(d)
    finally:
        d.close()
        s.close()


def integrity_ok(path: Path) -> bool:
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        row = c.execute("PRAGMA integrity_check").fetchone()
        return bool(row and row[0] == "ok")
    finally:
        c.close()


def prune(out_dir: Path, keep: int) -> list[Path]:
    files = sorted(out_dir.glob("stock_dashboard.*.db"), reverse=True)
    removed = []
    for p in files[keep:]:
        p.unlink()
        removed.append(p)
    return removed


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="母库备份 + 完整性校验")
    ap.add_argument("--src", default=str(SRC))
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT))
    ap.add_argument("--keep", type=int, default=14)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    src = Path(args.src)
    out = Path(args.out_dir)
    if not src.exists():
        print(f"源库不存在: {src}")
        return 2
    dst = out / f"stock_dashboard.{datetime.now().strftime('%Y%m%dT%H%M%S')}.db"
    print({"src": str(src), "dst": str(dst), "dry_run": args.dry_run})
    if args.dry_run:
        return 0
    backup_db(src, dst)
    ok = integrity_ok(dst)
    removed = prune(out, max(1, args.keep))
    print({"integrity": "ok" if ok else "FAIL", "removed": len(removed)})
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
