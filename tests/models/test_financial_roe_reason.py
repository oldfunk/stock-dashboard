"""S4：ROE 5 年为空时写可解释原因，不把空值转 0。"""
import pytest

from src.models import database as db_mod


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(db_mod, "get_db_path", lambda: str(tmp_path / "d.db"))
    db_mod.init_database()
    return db_mod


def test_rebuild_sets_roe_unavailable_reason(db):
    rows = []
    for year in range(2016, 2026):
        rows.append({
            "stock_code": "688520",
            "report_date": f"{year}-12-31",
            "roe": -10.0 if year <= 2020 else None,
            "net_margin": -5.0,
            "debt_ratio": 50.0,
        })
    db.FinancialHistoryDAO().batch_save(rows)
    from src.collector.akshare_fetcher import rebuild_financial_summaries
    rebuild_financial_summaries([{"code": "688520"}])
    s = db.FinancialSummaryDAO().get("688520")
    assert s["roe_5y_avg"] is None
    assert s["roe_unavailable_reason"]
    assert "负权益" in s["roe_unavailable_reason"]
