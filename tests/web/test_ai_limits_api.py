"""每日批次限速 API：GET/POST + 校验（2026-12-07）。"""
import yaml
import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    from src.models import database as db_mod
    db_path = str(tmp_path / "test.db")
    monkeypatch.setattr(db_mod, "get_db_path", lambda: db_path)
    db_mod.init_database()
    from src.scheduler import MarketScheduler
    monkeypatch.setattr(MarketScheduler, "start", lambda self: None)
    monkeypatch.setattr(MarketScheduler, "stop", lambda self: None)
    monkeypatch.setattr("src.config.start_config_watcher", lambda *a, **k: None)
    monkeypatch.setattr("src.config.stop_config_watcher", lambda *a, **k: None)
    from src.web.routes import app
    return TestClient(app)


def test_ai_limits_get_and_set(client, tmp_path, monkeypatch):
    from src import llm_config
    lp = tmp_path / "local.yaml"
    monkeypatch.setattr(llm_config, "_default_local_path", lambda: lp)
    monkeypatch.setattr("src.config.load_config", lambda: {"ai": {}})

    r = client.get("/api/ai/limits")
    assert r.status_code == 200
    assert r.json()["daily_concurrency"] == 2
    assert r.json()["rpm_limit"] == 40
    assert r.json()["max_retries"] == 4
    assert r.json()["llm_timeout"] == 300

    r = client.post("/api/ai/limits", json={
        "daily_concurrency": 6,
        "daily_interval_seconds": 0,
        "llm_timeout": 360,
        "rpm_limit": 60,
        "max_retries": 5,
    })
    assert r.status_code == 200
    assert r.json() == {"daily_concurrency": 6,
                        "daily_interval_seconds": 0,
                        "llm_timeout": 360,
                        "rpm_limit": 60,
                        "max_retries": 5}
    saved = yaml.safe_load(lp.read_text(encoding="utf-8"))["ai"]
    assert saved["daily_concurrency"] == 6
    assert saved["rpm_limit"] == 60
    assert saved["max_retries"] == 5
    assert saved["llm_timeout"] == 360

    r = client.post("/api/ai/limits", json={
        "daily_concurrency": 0,
        "daily_interval_seconds": 1,
        "llm_timeout": 300,
        "rpm_limit": 0,
        "max_retries": 4,
    })
    assert r.status_code == 400
    assert "每日并发" in r.json()["detail"]
