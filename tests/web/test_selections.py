"""历史选股页：轮次、选中/未选中与原因（2026-12-09）。"""
import pytest
from fastapi.testclient import TestClient

from src.models import database as db_mod
from src.models.database import db_conn


@pytest.fixture
def client(tmp_path, monkeypatch):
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


def _seed():
    with db_conn() as conn:
        conn.execute(
            "INSERT INTO run_log (run_id, start_time, status, total_stocks, "
            "screened_count) VALUES ('r1','2026-12-08T15:30:00','completed',"
            "5527,2)")
        rows = [
            ("000001", "平安银行", 90.0, 1, 1, None),
            ("000002", "万科A", 80.0, 1, 2, None),
            ("000003", "国农科技", 70.0, 0, 3, "排名第 3，未进入 Top2"),
        ]
        for code, name, score, sel, rank, reason in rows:
            conn.execute(
                "INSERT INTO screening_result (run_id, run_date, code, name, "
                "score, selected_for_ai, rank, excluded_stage, excluded_reason) "
                "VALUES ('r1','2026-12-08',?,?,?,?,?,?,?)",
                (code, name, score, sel, rank,
                 None if sel else "top_n", reason))


def test_selections_page_lists_selected_and_excluded(client):
    _seed()
    r = client.get("/selections")
    assert r.status_code == 200
    text = r.text
    assert "平安银行" in text and "万科A" in text
    assert "国农科技" in text
    assert "未进入 Top2" in text
    assert "选中 <b>2</b>" in text


def test_selections_page_empty(client):
    r = client.get("/selections")
    assert r.status_code == 200
    assert "暂无历史选股记录" in r.text


def test_enrich_fills_name_and_price_from_snapshot(client):
    from src.web.routes import _enrich_stocks
    with db_conn() as conn:
        conn.execute(
            "INSERT INTO stock_snapshot (code, name, market, pe, pb, market_cap, "
            "current_price, roe, snapshot_date) VALUES "
            "('000002','历史股','A',10.0,1.2,100.0,8.5,12.0,'2026-12-08')")
    stock = {'code': '000002', 'name': '', 'score': 80,
             'current_price': None, 'pe': None, 'pb': None, 'roe': None,
             'ai_analysis': '', 'ai_trade_strategy': ''}
    _enrich_stocks([stock])
    assert stock['name'] == '历史股'
    assert stock['current_price'] == 8.5
