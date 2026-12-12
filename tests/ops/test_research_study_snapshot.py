"""研究快照 R6-lite：表复制、manifest、sha256（2026-12-12）。"""
import sqlite3

from scripts import research_study_snapshot as s


def test_create_snapshot_and_manifest(tmp_path, monkeypatch):
    src = tmp_path / "src.db"
    c = sqlite3.connect(src)
    c.execute("create table screening_result (run_id text, code text)")
    c.execute("insert into screening_result values ('r1','000001')")
    c.execute("create table daily_close (code text, trade_date text, close real)")
    c.execute("insert into daily_close values ('000001','2026-12-11',10.0)")
    c.commit()
    c.close()
    out = tmp_path / "snapshots"
    rep = s.create_snapshot(src, out, tables=("screening_result", "daily_close"))
    assert rep["tables"]["screening_result"] == 1
    assert rep["tables"]["daily_close"] == 1
    assert rep["sha256"]
    db = sqlite3.connect(rep["path"])
    assert db.execute("select code from screening_result").fetchone()[0] == "000001"
    db.close()
    manifest = (out / f"{rep['snapshot_id']}.manifest.json")
    assert manifest.exists()
