"""开工必读上下文预算检查（2026-12-19）。"""
from pathlib import Path

from scripts import check_context_budget as c


def _tree(tmp_path, handoff_lines=10, month_bytes=100):
    docs = tmp_path / "docs"
    (docs / "iteration-log").mkdir(parents=True)
    (docs / "handoff.md").write_text(
        "\n".join(f"line {i}" for i in range(handoff_lines)) + "\n",
        encoding="utf-8")
    (docs / "iteration-log.md").write_text("# index\n", encoding="utf-8")
    (docs / "architecture.md").write_text("arch\n", encoding="utf-8")
    (docs / "iteration-log" / "2026-12.md").write_text(
        "x" * month_bytes, encoding="utf-8")
    return tmp_path


def test_budget_passes_with_small_docs(tmp_path):
    rep = c.check_budget(_tree(tmp_path))
    assert rep["ok"], rep["failures"]
    assert rep["latest_month"] == "docs/iteration-log/2026-12.md"


def test_budget_rejects_long_handoff(tmp_path):
    rep = c.check_budget(_tree(tmp_path, handoff_lines=101))
    assert not rep["ok"]
    assert any("handoff" in x for x in rep["failures"])


def test_budget_rejects_oversized_total(tmp_path):
    rep = c.check_budget(_tree(tmp_path, month_bytes=130 * 1024))
    assert not rep["ok"]
    assert any("必读总量" in x for x in rep["failures"])


def test_current_repo_context_budget():
    rep = c.check_budget(Path(c.__file__).resolve().parents[1])
    assert rep["ok"], rep["failures"]
