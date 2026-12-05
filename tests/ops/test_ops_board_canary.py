"""板块级数据金丝雀（hermetic 临时库，不联网）。"""
import sqlite3

from scripts import ops_board_canary as c


def _db(tmp_path):
    path = tmp_path / "canary.db"
    conn = sqlite3.connect(path)
    conn.executescript("""
    CREATE TABLE stock_snapshot (code TEXT, name TEXT, market TEXT, sector TEXT);
    CREATE TABLE daily_close (code TEXT, trade_date TEXT, close REAL);
    CREATE TABLE kline_daily (code TEXT, trade_date TEXT, close REAL);
    CREATE TABLE financial_summary (stock_code TEXT);
    CREATE TABLE run_log (id INTEGER PRIMARY KEY, run_id TEXT, status TEXT,
                          screened_count INTEGER, total_stocks INTEGER);
    CREATE TABLE screening_result (run_id TEXT, code TEXT);
    """)
    codes = list(c.SAMPLES.values())
    for i, code in enumerate(codes):
        conn.execute("INSERT INTO stock_snapshot VALUES (?,?,?,?)",
                     (code, f"name{i}", "A", "行业"))
        conn.execute("INSERT INTO daily_close VALUES (?,?,?)",
                     (code, "2026-12-04", 10.0 + i))
        conn.execute("INSERT INTO kline_daily VALUES (?,?,?)",
                     (code, "2026-12-04", 10.0 + i))
        conn.execute("INSERT INTO financial_summary VALUES (?)", (code,))
    conn.execute("INSERT INTO run_log VALUES (1,'r1','completed',20,5)")
    # 12-05 00:00 的 review 批次 completed 但 total_stocks=0，不能被金丝雀选中
    conn.execute("INSERT INTO run_log VALUES (2,'r2_review','completed',5,0)")
    for i in range(20):
        conn.execute("INSERT INTO screening_result VALUES ('r1',?)",
                     (f"{i:06d}",))
    conn.commit()
    conn.close()
    return path


def test_canary_passes_healthy_db(tmp_path):
    report = c.run(_db(tmp_path))
    assert report["failures"] == []
    assert len(report["boards"]) == len(c.SAMPLES)


def test_canary_flags_missing_daily_close(tmp_path):
    path = _db(tmp_path)
    conn = sqlite3.connect(path)
    conn.execute("DELETE FROM daily_close WHERE code='920156'")
    conn.commit()
    conn.close()
    report = c.run(path)
    assert any("920156" in x and "daily_close" in x for x in report["failures"])


def test_canary_flags_missing_financial(tmp_path):
    path = _db(tmp_path)
    conn = sqlite3.connect(path)
    conn.execute("DELETE FROM financial_summary WHERE stock_code='600519'")
    conn.commit()
    conn.close()
    report = c.run(path)
    assert any("600519" in x and "financial" in x for x in report["failures"])


def test_canary_sector_null_is_warning(tmp_path):
    path = _db(tmp_path)
    conn = sqlite3.connect(path)
    conn.execute("UPDATE stock_snapshot SET sector=NULL WHERE code='000001'")
    conn.commit()
    conn.close()
    report = c.run(path)
    assert report["failures"] == []
    assert any("000001" in x and "sector" in x for x in report["warnings"])
