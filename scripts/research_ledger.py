#!/usr/bin/env python3
"""研究证据总账 CLI（2026-12-19）。

把分析脚本产出整理进 `research_evidence` / `research_action` 表，并给出下一步
动作；不写业务/纸盘/执行表，不改策略。

用法：
  python scripts/research_ledger.py sync
  python scripts/research_ledger.py sync --h003-json /tmp/h003.json --h004b-json /tmp/h004b.json
  python scripts/research_ledger.py show [--json] [--program H-006]
  python scripts/research_ledger.py next [--json]
  python scripts/research_ledger.py done ACT-H006-P11 --note "修复+单测+gate"
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.models.database import db_conn, init_database  # noqa: E402
from scripts import research_collectors as collectors  # noqa: E402
from src.research.dao import ResearchDAO  # noqa: E402
from src.research.ledger import LedgerError, ResearchLedger  # noqa: E402

DEFAULT_DB = ROOT / "data" / "db" / "stock_dashboard.db"
DEFAULT_CONFIG = ROOT / "config" / "config.yaml"


def _ensure_tables() -> None:
    with db_conn() as conn:
        names = {
            r["name"] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")
        }
    if not {"research_evidence", "research_action"} <= names:
        init_database()


def cmd_sync(args) -> dict:
    ledger = ResearchLedger()
    seeded = collectors.seed_actions(ledger)
    recorded: list[str] = []
    if not args.skip_h006:
        ev = collectors.collect_h006(
            args.db, asof=args.asof, config_path=args.config)
        ledger.record_evidence(**ev)
        recorded.append(ev["id"])
    if args.h004b_json:
        rep = collectors.load_json(args.h004b_json)
        ev = collectors.collect_h004b_json(rep, str(args.h004b_json))
        ledger.record_evidence(**ev)
        recorded.append(ev["id"])
    if args.h003_json:
        rep = collectors.load_json(args.h003_json)
        ev = collectors.collect_h003_json(rep, str(args.h003_json))
        ledger.record_evidence(**ev)
        recorded.append(ev["id"])
    if args.h006_study_json:
        rep = collectors.load_json(args.h006_study_json)
        snap = ((rep.get("snapshot") or {}).get("path") or "")
        ev = collectors.collect_h006_study_json(rep, snap)
        ledger.record_evidence(**ev)
        recorded.append(ev["id"])
    return {"recorded": recorded, **seeded}


def cmd_show(args) -> dict:
    dao = ResearchDAO()
    return {
        "evidence": dao.list_evidence(args.program or None, limit=100),
        "actions": dao.list_actions(args.program or None, None, limit=100),
    }


def cmd_next(args) -> dict:
    dao = ResearchDAO()
    return {"actions": dao.list_actions(args.program or None, "open",
                                        limit=args.limit)}


def _print_show(rep: dict) -> None:
    print("# 研究证据总账")
    if not rep["evidence"]:
        print("（暂无证据）")
    for e in rep["evidence"]:
        print(
            f"- [{e['id']}] {e['program_id']} {e['kind']} "
            f"asof={e.get('asof') or '-'} status={e['status']} :: "
            f"{e['conclusion']}")
        print(f"    script={e.get('script') or '-'} "
              f"artifacts={','.join(e.get('artifacts') or []) or '-'}")
    print("\n# 下一步动作")
    if not rep["actions"]:
        print("（暂无动作）")
    for a in rep["actions"]:
        mark = "x" if a.get("status") == "done" else " "
        print(
            f"- [{mark}] P{a.get('priority', 3)} {a['id']} "
            f"[{a.get('status')}] {a['title']} "
            f"(evidence={','.join(a.get('evidence_ids') or []) or '-'})")
        if a.get("notes"):
            print(f"    notes={a['notes']}")


def _print_actions(actions: list[dict]) -> None:
    if not actions:
        print("（没有 open 动作）")
        return
    for a in actions:
        print(
            f"- P{a.get('priority', 3)} {a['id']} {a['program_id']} "
            f"{a['title']} (evidence="
            f"{','.join(a.get('evidence_ids') or []) or '-'})")


def main(argv: list[str] | None = None) -> int:
    from src.models.database import get_db_path
    _ensure_tables()
    ap = argparse.ArgumentParser(description="研究证据总账")
    ap.add_argument("--db", default=str(get_db_path()),
                    help="研究数据源库（默认 STOCK_DASHBOARD_DB/生产库）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_sync = sub.add_parser("sync", help="采集真实分析输出 + 幂等播种动作")
    p_sync.add_argument("--db", dest="db_source", default=None,
                        help="H-006 诊断的数据源库（默认同全局 --db）")
    p_sync.add_argument("--config", default=str(DEFAULT_CONFIG))
    p_sync.add_argument("--asof", default=None)
    p_sync.add_argument("--h003-json", default="")
    p_sync.add_argument("--h004b-json", default="")
    p_sync.add_argument("--h006-study-json", default="")
    p_sync.add_argument("--skip-h006", action="store_true")
    p_sync.add_argument("--json", action="store_true")

    p_show = sub.add_parser("show", help="查看证据总账与动作")
    p_show.add_argument("--program", default="")
    p_show.add_argument("--json", action="store_true")

    p_next = sub.add_parser("next", help="只列 open 动作")
    p_next.add_argument("--program", default="")
    p_next.add_argument("--limit", type=int, default=100)
    p_next.add_argument("--json", action="store_true")

    p_done = sub.add_parser("done", help="把动作标记 done 并追加备注")
    p_done.add_argument("action_id")
    p_done.add_argument("--note", default="")
    p_done.add_argument("--json", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "sync":
        if getattr(args, "db_source", None):
            args.db = args.db_source
        rep = cmd_sync(args)
        if args.json:
            print(json.dumps(rep, ensure_ascii=False, indent=2))
        else:
            print("研究总账同步：evidence="
                  f"{','.join(rep['recorded']) or '-'}；"
                  f"新增动作={','.join(rep['inserted']) or '-'}；"
                  f"已有动作={len(rep['existing'])}")
        return 0
    if args.cmd == "show":
        rep = cmd_show(args)
        if args.json:
            print(json.dumps(rep, ensure_ascii=False, indent=2))
        else:
            _print_show(rep)
        return 0
    if args.cmd == "next":
        rep = cmd_next(args)
        if args.json:
            print(json.dumps(rep, ensure_ascii=False, indent=2))
        else:
            _print_actions(rep["actions"])
        return 0
    if args.cmd == "done":
        try:
            row = ResearchLedger().mark_action_done(args.action_id, args.note)
        except LedgerError as exc:
            print(f"失败: {exc}", file=sys.stderr)
            return 2
        if args.json:
            print(json.dumps(row, ensure_ascii=False, indent=2))
        else:
            print(f"{row['id']} -> {row['status']} notes={row.get('notes') or '-'}")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
