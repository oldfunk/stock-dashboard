"""AI 尝试台账 + 候补补位（2026-12-12）。"""
from src.models import database as db_mod
from src.models.database import AiAnalysisAttemptDAO, db_conn
from src.scheduler import MarketScheduler


def _init(tmp_path, monkeypatch):
    db_path = str(tmp_path / "test.db")
    monkeypatch.setattr(db_mod, "get_db_path", lambda: db_path)
    db_mod.init_database()


def test_attempt_ledger_records_ok_and_failed(tmp_path, monkeypatch):
    _init(tmp_path, monkeypatch)
    dao = AiAnalysisAttemptDAO()
    dao.log("r1", "000001", "ok", model="m", elapsed_ms=120,
            source="topn", prompt_tokens=10, completion_tokens=20)
    dao.log("r1", "000002", "failed", model="m", reason="timeout",
            elapsed_ms=300, source="watchlist")
    rows = dao.list_by_run("r1")
    assert [r["status"] for r in rows] == ["ok", "failed"]
    assert rows[0]["source"] == "topn"
    assert rows[1]["reason"] == "timeout"
    assert rows[1]["source"] == "watchlist"


def test_reserve_stocks_takes_excluded_rank_order(tmp_path, monkeypatch):
    _init(tmp_path, monkeypatch)
    with db_conn() as conn:
        for code, sel, rank in [
                ("000001", 1, 1), ("000002", 1, 2),
                ("000003", 0, 3), ("000004", 0, 4)]:
            conn.execute(
                "INSERT INTO screening_result (run_id, run_date, code, name, "
                "score, selected_for_ai, rank) VALUES "
                "('r1','2026-12-11',?,?,?,?,?)",
                (code, f"股票{code}", 90 - rank, sel, rank))
    out = MarketScheduler._reserve_stocks("r1", 1)
    assert [r["code"] for r in out] == ["000003"]
    assert out[0]["analysis_source"] == "reserve"
    assert out[0]["run_date"] == "2026-12-11"
