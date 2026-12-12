"""QFQ 调整价 PIT 审计（2026-12-13）。"""
import sqlite3
from datetime import date, timedelta

from scripts import qfq_pit_audit as q


def _rows(n=30, factor=1.5, jump_at=None, jump_to=1.6):
    d0 = date(2026, 1, 1)
    rows = []
    for i in range(n):
        day = (d0 + timedelta(days=i)).isoformat()
        close = 10.0 + i * 0.1
        f = factor if jump_at is None or i < jump_at else jump_to
        rows.append((day, close, close * f, f))
    return rows


def test_constant_factor_has_no_action_and_zero_diff():
    w = q._window({"000001": _rows()}, "000001", "2026-01-01", 20)
    assert w is not None
    assert w["jumps"] == []
    assert abs(w["ret_diff"]) < 1e-12


def test_factor_jump_at_exit_is_flagged():
    w = q._window({"000001": _rows(jump_at=21)}, "000001",
                  "2026-01-01", 20)
    assert w is not None
    assert len(w["jumps"]) == 1
    assert w["jumps"][0]["date"] == "2026-01-22"
    assert abs(w["ret_diff"]) > 0.01


def test_factor_jump_at_entry_does_not_affect_window():
    w = q._window({"000001": _rows(jump_at=1)}, "000001",
                  "2026-01-01", 20)
    assert w is not None
    assert w["jumps"] == []
    assert abs(w["ret_diff"]) < 1e-12


def _seed(path):
    c = sqlite3.connect(path)
    c.execute("create table screening_result (run_id text, run_date text, "
              "code text, name text, score real, market_cap real, "
              "selected_for_ai integer)")
    c.execute("create table kline_daily (code text, trade_date text, "
              "close real, close_adj real)")
    c.execute("create table benchmark_daily (code text, trade_date text, close real)")
    c.execute("insert into screening_result values "
              "('r1','2026-01-01','000001','A',80,100,1)")
    c.execute("insert into screening_result values "
              "('r1','2026-01-01','000002','B',70,100,1)")
    d0 = date(2026, 1, 1)
    for i in range(30):
        day = (d0 + timedelta(days=i)).isoformat()
        close = 10.0 + i * 0.1
        c.execute("insert into kline_daily values ('000001',?,?,?)",
                  (day, close, close * 1.5))
        f = 1.5 if i < 21 else 1.6
        c.execute("insert into kline_daily values ('000002',?,?,?)",
                  (day, close, close * f))
        c.execute("insert into benchmark_daily values ('sh000300',?,?)",
                  (day, 100.0 + i * 0.01))
    c.commit()
    c.close()


def test_run_audit_counts_action_and_clean_windows(tmp_path):
    db = tmp_path / "audit.db"
    _seed(db)
    rep = q.run_audit(db, horizons=(20,), n_boot=10)
    h = rep["horizons"][20]
    assert h["windows"] == 2
    assert h["action_windows"] == 1
    assert h["clean_windows"] == 1
    assert h["clean_max_abs_ret_diff"] == 0.0
    assert h["consistent_windows"] == 1
    assert h["excluded_windows"] == 1
    assert h["action_mean_ret_diff"] != 0
    # 无 stock_snapshot 时中性回归 fail-closed
    assert rep["neutral"][20]["all_n"] == 0
    assert rep["neutral"][20]["consistent_n"] == 0
