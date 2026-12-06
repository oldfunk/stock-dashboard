"""sector_csrc 结构（S3）：不覆盖 sector，每日快照保值，显示层兜底。"""
import pytest

from src.models import database as db_mod


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(db_mod, "get_db_path", lambda: str(tmp_path / "d.db"))
    db_mod.init_database()
    return db_mod


def _snap(**kw):
    base = {"code": "920000", "name": "安徽凤凰", "market": "A",
            "snapshot_date": "2026-12-04", "sector": None}
    base.update(kw)
    return base


def test_save_batch_preserves_sector_csrc(db):
    dao = db.StockSnapshotDAO()
    dao.save_batch([_snap(sector_csrc="汽车制造业",
                          sector_source="cninfo_csrc",
                          sector_level="csrc大类")])
    # 后续每日快照不带兜底字段，不能擦掉
    dao.save_batch([_snap()])
    row = dao.get_by_code("920000")
    assert row["sector"] is None
    assert row["sector_csrc"] == "汽车制造业"
    assert row["sector_source"] == "cninfo_csrc"


def test_backfill_does_not_touch_sector_and_display_falls_back(db):
    dao = db.StockSnapshotDAO()
    dao.save_batch([_snap(sector="酿酒行业")])
    dao.backfill_sector_csrc([{"code": "920000", "sector_csrc": "汽车制造业"}])
    row = dao.get_by_code("920000")
    assert row["sector"] == "酿酒行业"
    assert row["sector_csrc"] == "汽车制造业"
    assert dao.get_sector_map()["920000"] == "酿酒行业"


def test_sector_map_uses_csrc_prefix_when_sector_missing(db):
    dao = db.StockSnapshotDAO()
    dao.save_batch([_snap()])
    dao.backfill_sector_csrc([{"code": "920000", "sector_csrc": "汽车制造业"}])
    assert dao.get_sector_map()["920000"] == "CSRC:汽车制造业"
