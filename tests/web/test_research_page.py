"""R5 研究页：五块只读视图可渲染，空值不崩。"""
import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    from src.models import database as db_mod
    monkeypatch.setattr(db_mod, "get_db_path", lambda: str(tmp_path / "w.db"))
    db_mod.init_database()
    from src.research.dao import ResearchDAO
    dao = ResearchDAO()
    dao.insert_hypothesis({"id": "H-T1", "prior": "p", "statement": "测试假设",
                           "universe": "A", "status": "locked",
                           "created_at": "2026-11-01T00:00:00"})
    dao.insert_experiment({"id": "E-T1", "hypothesis_id": "H-T1",
                           "status": "done", "verdict": "inconclusive",
                           "data_snapshot_id": "DS-T1", "code_commit": "abc",
                           "config_hash": "h", "plan": {},
                           "created_at": "2026-11-01T00:00:00"})
    dao.insert_result({"id": "R-T1", "experiment_id": "E-T1",
                       "metric": "excess", "value": 1.0, "sample_size": 30,
                       "created_at": "2026-11-01T00:00:00"})
    monkeypatch.setattr("src.scheduler.MarketScheduler.start", lambda self: None)
    monkeypatch.setattr("src.scheduler.MarketScheduler.stop", lambda self: None)
    monkeypatch.setattr("src.config.start_config_watcher", lambda *a, **k: None)
    monkeypatch.setattr("src.config.stop_config_watcher", lambda *a, **k: None)
    from src.web.routes import app
    return TestClient(app)


def test_research_page_renders_five_blocks(client):
    r = client.get("/research")
    assert r.status_code == 200
    text = r.text
    for block in ("市场状态", "假设", "实验", "策略与部署", "决策"):
        assert block in text
    assert "H-T1" in text and "E-T1" in text
    assert "excess=1.0" in text
    assert "暂无决策记录" in text


def test_research_page_empty_states(tmp_path, monkeypatch):
    from src.models import database as db_mod
    monkeypatch.setattr(db_mod, "get_db_path", lambda: str(tmp_path / "e.db"))
    db_mod.init_database()
    monkeypatch.setattr("src.scheduler.MarketScheduler.start", lambda self: None)
    monkeypatch.setattr("src.scheduler.MarketScheduler.stop", lambda self: None)
    monkeypatch.setattr("src.config.start_config_watcher", lambda *a, **k: None)
    monkeypatch.setattr("src.config.stop_config_watcher", lambda *a, **k: None)
    from src.web.routes import app
    r = TestClient(app).get("/research")
    assert r.status_code == 200
    assert "暂无假设" in r.text
