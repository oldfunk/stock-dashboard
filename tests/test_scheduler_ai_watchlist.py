"""AI 批次追加钉选/观察池（2026-12-09）。"""
from src.models import database as db_mod
from src.models.database import db_conn
from src.scheduler import MarketScheduler


def test_append_watchlist_and_ai_pool_once(tmp_path, monkeypatch):
    db_path = str(tmp_path / "test.db")
    monkeypatch.setattr(db_mod, "get_db_path", lambda: db_path)
    db_mod.init_database()
    with db_conn() as conn:
        conn.execute(
            "INSERT INTO watchlist (code, name, added_at) "
            "VALUES ('000002','钉选股','2026-12-01T00:00:00')")
        conn.execute(
            "INSERT INTO ai_watchlist (code, name, added_at, status) "
            "VALUES ('000003','观察股','2026-12-01T00:00:00','core')")
        conn.execute(
            "INSERT INTO stock_snapshot (code, name, market, pe, roe, "
            "snapshot_date) VALUES ('000002','钉选股','A',10.0,12.0,"
            "'2026-12-08')")

    current = [{'code': '000001', 'name': '当前股', 'run_id': 'r1'}]
    out = MarketScheduler._append_watchlist_stocks(current, '20261209_153000')
    assert [s['code'] for s in out] == ['000001', '000002', '000003']
    assert out[1]['name'] == '钉选股'
    assert out[1]['pe'] == 10.0
    assert out[1]['run_date'] == '2026-12-09'
    assert out[1]['analysis_source'] == 'watchlist'
    assert out[2]['name'] == '观察股'
