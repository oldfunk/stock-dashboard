"""研究证据总账 API 与研究页展示（2026-12-19）。"""
import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    from src.models import database as db_mod
    monkeypatch.setattr(db_mod, "get_db_path", lambda: str(tmp_path / "r.db"))
    db_mod.init_database()
    monkeypatch.setattr("src.scheduler.MarketScheduler.start", lambda self: None)
    monkeypatch.setattr("src.scheduler.MarketScheduler.stop", lambda self: None)
    monkeypatch.setattr("src.config.start_config_watcher", lambda *a, **k: None)
    monkeypatch.setattr("src.config.stop_config_watcher", lambda *a, **k: None)
    from src.web.routes import app
    return TestClient(app)


def test_research_ledger_endpoints_empty(client):
    assert client.get("/api/data/research/evidence").json()["items"] == []
    assert client.get("/api/data/research/actions").json()["items"] == []


def test_research_ledger_api_and_page(client):
    from src.research.ledger import ResearchLedger
    ledger = ResearchLedger()
    ledger.record_evidence(
        id="EV-T1", program_id="H-006", kind="diagnostic",
        asof="2026-12-18", status="diagnostic", conclusion="测试结论",
        metrics={"passed": 27}, next_action_ids=["ACT-T1"],
        artifacts=["docs/h-006-a-share-potential.md"])
    ledger.record_action(id="ACT-T1", program_id="H-006", priority=1,
                         title="测试动作", evidence_ids=["EV-T1"])
    items = client.get("/api/data/research/evidence").json()["items"]
    assert items[0]["id"] == "EV-T1"
    assert items[0]["metrics"]["passed"] == 27
    assert items[0]["next_action_ids"] == ["ACT-T1"]
    actions = client.get("/api/data/research/actions").json()["items"]
    assert actions[0]["id"] == "ACT-T1"
    assert actions[0]["evidence_ids"] == ["EV-T1"]
    only_open = client.get("/api/data/research/actions",
                           params={"status": "done"}).json()["items"]
    assert only_open == []

    page = client.get("/research")
    assert page.status_code == 200
    text = page.text
    assert "研究证据总账与下一步动作" in text
    assert "EV-T1" in text and "ACT-T1" in text
    assert "测试结论" in text
