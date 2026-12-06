#!/usr/bin/env python3
"""研究实验快照审计（只读，2026-12-07）。

R6 要求“从 ID 可重跑”。先检查每个实验的 data_snapshot_id 是否真实存在；
不存在就是 R6 blocked，不能拿结果表冒充可复现。

用法：
  python scripts/research_snapshot_audit.py
  python scripts/research_snapshot_audit.py --json
  python scripts/research_snapshot_audit.py --strict
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.research.dao import ResearchDAO  # noqa: E402
from src.research.snapshot import SnapshotError, verify_snapshot  # noqa: E402


def run(dao=None, verifier=verify_snapshot) -> dict:
    dao = dao or ResearchDAO()
    rows = dao.list_experiments(limit=500)
    out = []
    for e in rows:
        sid = e.get("data_snapshot_id")
        try:
            verifier(sid)
            status, error = "ok", None
        except SnapshotError as exc:
            status, error = "missing", str(exc)
        except Exception as exc:  # noqa: BLE001 - 审计只报告
            status, error = "error", f"{type(exc).__name__}: {exc}"
        out.append({"experiment_id": e.get("id"),
                    "hypothesis_id": e.get("hypothesis_id"),
                    "snapshot_id": sid, "status": status, "error": error})
    missing = [r for r in out if r["status"] != "ok"]
    return {"experiments": out, "missing": missing,
            "ok": not missing}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="研究实验快照审计（只读）")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args(argv)
    rep = run()
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print("# 研究实验快照审计")
        for r in rep["experiments"]:
            print(f"- {r['experiment_id']} snapshot={r['snapshot_id']} "
                  f"{r['status']}" + (f" ({r['error']})" if r["error"] else ""))
        print("结论:", "PASS" if rep["ok"] else "BLOCKED")
    return 1 if (args.strict and not rep["ok"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
