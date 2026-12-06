"""已知缺口台账（S2/S4）：allowlist 有来源/到期日，ROE 空值有原因。"""
import pytest

from src.models import database as db_mod


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(db_mod, "get_db_path", lambda: str(tmp_path / "d.db"))
    db_mod.init_database()
    return db_mod


def test_expected_no_kline_seed_and_expiry(db, monkeypatch):
    from src import data_gaps
    assert data_gaps.seed_expected_no_kline() == len(
        data_gaps.EXPECTED_NO_KLINE_SEED)
    rows = data_gaps.load_expected_no_kline(today="2026-12-06")
    assert "920305" in rows and not rows["920305"]["expired"]
    rows = data_gaps.load_expected_no_kline(today="2028-01-01")
    assert rows["920305"]["expired"] is True


def test_known_data_gaps_seed(db):
    from src import data_gaps
    assert data_gaps.seed_known_data_gaps() == 1
    gaps = data_gaps.load_known_data_gaps()
    assert "analysis_month_2026_10" in gaps


def test_roe_unavailable_reason_negative_equity():
    from src.data_gaps import roe_unavailable_reason
    r = roe_unavailable_reason(None, -207.26, 0)
    assert "负权益" in r and "-207.26" in r
    assert roe_unavailable_reason(10.0, 8.0, 5) is None
    assert "无ROE" in roe_unavailable_reason(None, None, 0)
