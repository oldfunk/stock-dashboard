#!/usr/bin/env python3
"""研究快照（R6-lite，2026-12-12）。

把研究所需表复制到只读 SQLite 快照，并写 sha256 manifest；供 H-003/H-004
等研究从固定副本重跑，避免“生产库一变、结果不可复现”。

用法：
  python scripts/research_study_snapshot.py
  python scripts/research_study_snapshot.py --out-dir data/snapshots --keep 5
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.models.database import now_cn  # noqa: E402
from src.utils import safe_identifier  # noqa: E402

DEFAULT_SRC = ROOT / "data" / "db" / "stock_dashboard.db"
DEFAULT_OUT = ROOT / "data" / "snapshots"
TABLES = ("screening_result", "daily_close", "kline_daily",
          "benchmark_daily", "stock_snapshot", "financial_summary")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def create_snapshot(src: Path = DEFAULT_SRC, out_dir: Path = DEFAULT_OUT,
                    tables=TABLES) -> dict:
    src = Path(src)
    out_dir = Path(out_dir)
    if not src.exists():
        raise FileNotFoundError(f"源库不存在: {src}")
    out_dir.mkdir(parents=True, exist_ok=True)
    snapshot_id = "study-" + datetime.now().strftime("%Y%m%dT%H%M%S")
    path = out_dir / f"{snapshot_id}.db"

    conn = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    try:
        conn.execute("ATTACH DATABASE ? AS dst", (str(path),))
        for table in tables:
            table = safe_identifier(table, "表名")
            found = conn.execute(
                "SELECT 1 FROM main.sqlite_master WHERE type='table' AND name=?",
                (table,)).fetchone()
            if not found:
                raise ValueError(f"源库缺表: {table}")
            if table == "kline_daily":
                # 只复制候选池涉及到的代码，避免把 1500 万行全量历史塞进快照。
                conn.execute(
                    "CREATE TABLE dst.kline_daily AS SELECT * FROM main.kline_daily "
                    "WHERE code IN (SELECT DISTINCT code FROM main.screening_result)")
            else:
                conn.execute(
                    f"CREATE TABLE dst.{table} AS SELECT * FROM main.{table}")
        conn.commit()
        conn.execute("DETACH DATABASE dst")
    finally:
        conn.close()

    check = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        ok = check.execute("PRAGMA integrity_check").fetchone()[0]
        counts = {}
        for table in tables:
            counts[table] = check.execute(
                f"SELECT COUNT(*) FROM {safe_identifier(table, '表名')}"
            ).fetchone()[0]
    finally:
        check.close()
    if ok != "ok":
        raise RuntimeError(f"快照完整性失败: {ok}")

    manifest = {
        "snapshot_id": snapshot_id,
        "path": str(path),
        "source": str(src),
        "created_at": now_cn().isoformat(),
        "sha256": _sha256(path),
        "size": path.stat().st_size,
        "tables": counts,
        "note": "R6-lite 只读副本；历史实验仍 blocked，不补假数据。",
    }
    (out_dir / f"{snapshot_id}.manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def prune(out_dir: Path, keep: int = 5) -> list[str]:
    files = sorted(Path(out_dir).glob("study-*.db"), reverse=True)
    removed = []
    for p in files[int(keep):]:
        p.unlink()
        m = p.with_suffix(".manifest.json")
        if m.exists():
            m.unlink()
        removed.append(str(p))
    return removed


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="研究快照（R6-lite）")
    ap.add_argument("--src", default=str(DEFAULT_SRC))
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT))
    ap.add_argument("--keep", type=int, default=5)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    rep = create_snapshot(Path(args.src), Path(args.out_dir))
    rep["removed"] = prune(Path(args.out_dir), max(1, args.keep))
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print(f"快照 {rep['snapshot_id']} -> {rep['path']} "
              f"{rep['size'] / 1e6:.1f}MB sha256={rep['sha256'][:12]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
