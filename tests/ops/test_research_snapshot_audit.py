"""R6 快照审计：缺快照必须 BLOCKED，不能只看结果行数。"""
from src.research.snapshot import SnapshotError
from scripts import research_snapshot_audit as a


class FakeDAO:
    def list_experiments(self, limit=500):
        return [{"id": "E-OK", "hypothesis_id": "H", "data_snapshot_id": "DS-OK"},
                {"id": "E-BAD", "hypothesis_id": "H", "data_snapshot_id": "DS-BAD"}]


def _verify(sid):
    if sid == "DS-BAD":
        raise SnapshotError("快照不存在: DS-BAD")
    return {}


def test_audit_blocks_missing_snapshot():
    rep = a.run(FakeDAO(), _verify)
    assert rep["ok"] is False
    assert [r["experiment_id"] for r in rep["missing"]] == ["E-BAD"]


def test_audit_passes_all_present():
    rep = a.run(FakeDAO(), lambda sid: {})
    assert rep["ok"] is True and rep["missing"] == []
