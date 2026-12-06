"""母库备份脚本（Q4）：复制、完整性、保留轮转。"""
import sqlite3

from scripts import backup_mother_db as b


def test_backup_and_integrity(tmp_path):
    src = tmp_path / "src.db"
    c = sqlite3.connect(src)
    c.execute("create table t (id integer)")
    c.execute("insert into t values (1)")
    c.commit()
    c.close()
    dst = tmp_path / "out" / "copy.db"
    b.backup_db(src, dst)
    assert b.integrity_ok(dst)
    c = sqlite3.connect(dst)
    assert c.execute("select count(*) from t").fetchone()[0] == 1
    c.close()


def test_prune_keeps_newest(tmp_path):
    for i in range(3):
        (tmp_path / f"stock_dashboard.2026120{i}T000000.db").write_text("x")
    removed = b.prune(tmp_path, 2)
    assert len(removed) == 1
    assert len(list(tmp_path.glob("stock_dashboard.*.db"))) == 2
