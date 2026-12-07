"""筛选漏斗只读报告：选中/未选中计数与原因（2026-12-08）。"""
from scripts import screen_funnel as f
from src.models import database as db_mod
from src.models.database import db_conn


def _seed(tmp_path, monkeypatch):
    db_path = str(tmp_path / "test.db")
    monkeypatch.setattr(db_mod, "get_db_path", lambda: db_path)
    db_mod.init_database()
    with db_conn() as conn:
        conn.execute(
            "INSERT INTO run_log (run_id, start_time, status, total_stocks, "
            "screened_count) VALUES ('r1','2026-12-07T15:30:00','completed',"
            "5527,3)")
        for i, (sel, rank) in enumerate(
                [(1, 1), (1, 2), (1, 3), (0, 4), (0, 5)]):
            conn.execute(
                "INSERT INTO screening_result (run_id, run_date, code, name, "
                "score, selected_for_ai, rank, excluded_stage, excluded_reason) "
                "VALUES (?, '2026-12-07', ?, ?, ?, ?, ?, ?, ?)",
                ("r1", f"00000{i}", f"股票{i}", 100 - i, sel, rank,
                 None if sel else "top_n",
                 None if sel else f"排名第 {rank}，未进入 Top3"))


def test_funnel_counts_and_lists(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    rep = f.run_funnel("r1", limit=10)
    assert rep["status"] == "completed"
    assert rep["total_stocks"] == 5527
    assert rep["saved"] == 5
    assert rep["selected"] == 3
    assert rep["excluded"] == 2
    assert [r["code"] for r in rep["selected_rows"]] == [
        "000000", "000001", "000002"]
    assert [r["rank"] for r in rep["excluded_rows"]] == [4, 5]
    assert "Top3" in rep["excluded_rows"][0]["excluded_reason"]


def test_funnel_latest_completed_run(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    rep = f.run_funnel()
    assert rep["run_id"] == "r1"
    assert rep["selected"] == 3
