"""研究证据总账服务（2026-12-19，H-006 执行闭环）。

把每个分析脚本的真实输出（JSON）整理成结构化证据，并绑定下一步动作：
- 证据：谁（program/kind）、何时（asof）、结论、指标、脚本/命令、文档路径、动作链接；
- 动作：优先级、状态（open/done/blocked/cancelled）、证据链接、备注；
- 写入只进研究表（research_evidence / research_action），不碰业务/纸盘/执行。
"""

from __future__ import annotations

import json
from typing import Any

from src.models.database import now_cn
from src.research.dao import ResearchDAO

EVIDENCE_STATUSES = ("diagnostic", "inconclusive", "supported",
                     "rejected", "blocked")
ACTION_STATUSES = ("open", "done", "blocked", "cancelled")


class LedgerError(ValueError):
    """证据/动作账本校验失败（fail-closed，不落半截数据）。"""


def _require_text(data: dict[str, Any], fields: tuple[str, ...],
                  entity: str) -> None:
    missing = [
        f for f in fields
        if not isinstance(data.get(f), str) or not data.get(f).strip()
    ]
    if missing:
        raise LedgerError(f"{entity} 缺少/为空字段: {', '.join(missing)}")


def _json_safe(value: Any, name: str) -> None:
    try:
        json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise LedgerError(f"{name} 必须可 JSON 序列化且不含 NaN: {exc}") from exc


def _str_list(value: Any, name: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, (list, tuple)):
        raise LedgerError(f"{name} 必须是字符串列表")
    out = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise LedgerError(f"{name} 必须是字符串列表")
        out.append(item)
    return list(out)


class ResearchLedger:
    def __init__(self, dao: ResearchDAO | None = None):
        self.dao = dao or ResearchDAO()

    # ── 证据 ──────────────────────────────────────────────────────────────
    def record_evidence(self, *, id: str, program_id: str, kind: str,
                        conclusion: str, metrics: dict,
                        asof: str | None = None,
                        status: str = "diagnostic",
                        script: str = "", command: str = "",
                        data_source: str = "",
                        artifacts: list[str] | None = None,
                        next_action_ids: list[str] | None = None) -> dict:
        if not isinstance(metrics, dict):
            raise LedgerError("metrics 必须是 dict")
        _require_text(
            {"id": id, "program_id": program_id, "kind": kind,
             "conclusion": conclusion}, ("id", "program_id", "kind", "conclusion"),
            "evidence")
        if status not in EVIDENCE_STATUSES:
            raise LedgerError(f"evidence.status 非法: {status!r}")
        if asof is not None and not isinstance(asof, str):
            raise LedgerError("evidence.asof 必须是字符串或 None")
        _json_safe(metrics, "metrics")
        artifacts = _str_list(artifacts, "artifacts")
        next_action_ids = _str_list(next_action_ids, "next_action_ids")
        now = now_cn().isoformat()
        self.dao.upsert_evidence({
            "id": id, "program_id": program_id, "kind": kind,
            "asof": asof, "status": status, "conclusion": conclusion,
            "metrics": metrics, "next_action_ids": next_action_ids,
            "script": script, "command": command, "data_source": data_source,
            "artifacts": artifacts, "updated_at": now,
        })
        return self.dao.get_evidence(id)

    def list_evidence(self, program_id: str | None = None,
                      limit: int = 100) -> list[dict]:
        return self.dao.list_evidence(program_id, limit)

    # ── 动作 ──────────────────────────────────────────────────────────────
    def record_action(self, *, id: str, program_id: str, title: str,
                      priority: int = 3, status: str = "open",
                      evidence_ids: list[str] | None = None,
                      owner: str = "mother", due_date: str = "",
                      notes: str = "") -> dict:
        _require_text({"id": id, "program_id": program_id, "title": title},
                      ("id", "program_id", "title"), "action")
        if isinstance(priority, bool) or not isinstance(priority, int) \
                or not 1 <= priority <= 9:
            raise LedgerError("action.priority 必须是 1-9 整数")
        if status not in ACTION_STATUSES:
            raise LedgerError(f"action.status 非法: {status!r}")
        evidence_ids = _str_list(evidence_ids, "evidence_ids")
        now = now_cn().isoformat()
        self.dao.upsert_action({
            "id": id, "program_id": program_id, "priority": priority,
            "title": title, "status": status, "evidence_ids": evidence_ids,
            "owner": owner, "due_date": due_date, "notes": notes,
            "updated_at": now,
            "completed_at": now if status == "done" else None,
        })
        return self.dao.get_action(id)

    def seed_action(self, spec: dict) -> tuple[dict, bool]:
        """幂等播种：已有动作不覆盖状态/备注/完成时间。"""
        existing = self.dao.get_action(spec.get("id", ""))
        if existing is not None:
            return existing, False
        return self.record_action(**spec), True

    def list_actions(self, program_id: str | None = None,
                     status: str | None = None, limit: int = 100) -> list[dict]:
        return self.dao.list_actions(program_id, status, limit)

    def open_actions(self, program_id: str | None = None,
                     limit: int = 100) -> list[dict]:
        return self.dao.list_actions(program_id, "open", limit)

    def update_action_status(self, action_id: str, status: str,
                             note: str | None = None) -> dict:
        if status not in ACTION_STATUSES:
            raise LedgerError(f"action.status 非法: {status!r}")
        current = self.dao.get_action(action_id)
        if current is None:
            raise LedgerError(f"动作不存在: {action_id}")
        notes = current.get("notes") or ""
        if note:
            notes = f"{notes}; {note}" if notes else note
        self.dao.update_action_status(action_id, status, notes=notes)
        return self.dao.get_action(action_id)

    def mark_action_done(self, action_id: str, note: str = "") -> dict:
        return self.update_action_status(action_id, "done", note)
