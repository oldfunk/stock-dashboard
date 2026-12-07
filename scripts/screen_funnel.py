#!/usr/bin/env python3
"""筛选漏斗只读报告（2026-12-08）。

读 screening_result 的台账：7 门通过者全量落库后，TopN 才 selected_for_ai=1。
输出每个 run 的“通过/保存/选中/未选中”以及排名靠后的原因，供人工审计。

用法：
  python scripts/screen_funnel.py
  python scripts/screen_funnel.py --run-id 20261207_153013
  python scripts/screen_funnel.py --limit 20 --json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.models.database import db_conn  # noqa: E402


def latest_completed_run() -> str:
    with db_conn() as conn:
        row = conn.execute(
            "SELECT run_id FROM run_log WHERE status = 'completed' "
            "ORDER BY run_id DESC LIMIT 1").fetchone()
    return row["run_id"] if row else ""


def run_funnel(run_id: str = "", limit: int = 20) -> dict:
    with db_conn() as conn:
        if not run_id:
            run_id = latest_completed_run()
        if not run_id:
            return {"run_id": "", "error": "没有 completed run"}
        run = conn.execute(
            "SELECT run_id, status, total_stocks, screened_count "
            "FROM run_log WHERE run_id = ?", (run_id,)).fetchone()
        rows = [dict(r) for r in conn.execute(
            "SELECT rank, code, name, score, selected_for_ai, excluded_stage, "
            "excluded_reason, reason FROM screening_result WHERE run_id = ? "
            "ORDER BY COALESCE(rank, 999999), score DESC", (run_id,))]
    selected = [r for r in rows if (r.get("selected_for_ai") or 0) == 1]
    excluded = [r for r in rows if (r.get("selected_for_ai") or 0) != 1]
    return {
        "run_id": run_id,
        "status": run["status"] if run else None,
        "total_stocks": run["total_stocks"] if run else None,
        "screened_count": run["screened_count"] if run else None,
        "saved": len(rows),
        "selected": len(selected),
        "excluded": len(excluded),
        "selected_rows": selected[:limit],
        "excluded_rows": excluded[:limit],
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="筛选漏斗只读报告")
    ap.add_argument("--run-id", default="")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    rep = run_funnel(args.run_id, max(1, args.limit))
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0 if not rep.get("error") else 1
    if rep.get("error"):
        print(rep["error"])
        return 1
    print(f"# run {rep['run_id']} status={rep['status']} "
          f"total={rep['total_stocks']} screened={rep['screened_count']}")
    print(f"# 7门通过/保存={rep['saved']} 选中={rep['selected']} "
          f"未选中={rep['excluded']}")
    print("选中：")
    for r in rep["selected_rows"]:
        print(f"  {r.get('rank') or '-':>3} {r['code']} {r['name']} "
              f"score={r.get('score')}")
    print("未选中（TopN 截断）：")
    for r in rep["excluded_rows"]:
        print(f"  {r.get('rank') or '-':>3} {r['code']} {r['name']} "
              f"score={r.get('score')} {r.get('excluded_reason') or ''}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
