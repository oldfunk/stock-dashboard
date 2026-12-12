"""H-003 初步研究脚本：前瞻收益/分组（2026-12-12）。"""
import sqlite3
from datetime import date, timedelta

from scripts import value_strategy_study as s


def _seed(path):
    c = sqlite3.connect(path)
    c.execute("create table screening_result (run_id text, run_date text, "
              "code text, name text, score real, market_cap real, "
              "selected_for_ai integer)")
    c.execute("create table kline_daily (code text, trade_date text, "
              "close_adj real, close real)")
    c.execute("create table benchmark_daily (code text, trade_date text, close real)")
    c.execute("insert into screening_result values "
              "('r1','2026-01-05','000001','大票',90,1000,1)")
    c.execute("insert into screening_result values "
              "('r1','2026-01-05','000002','小票',70,100,1)")
    d0 = date(2026, 1, 1)
    for i in range(40):
        d = (d0 + timedelta(days=i)).isoformat()
        c.execute("insert into kline_daily values ('000001',?,?,?)",
                  (d, 10.0 + i * 0.1, 10.0 + i * 0.1))
        c.execute("insert into kline_daily values ('000002',?,?,?)",
                  (d, 20.0 + i * 0.05, 20.0 + i * 0.05))
        c.execute("insert into benchmark_daily values ('sh000300',?,?)",
                  (d, 100.0 + i * 0.01))
    c.commit()
    c.close()


def test_run_returns_buckets_and_excess(tmp_path):
    db = tmp_path / "study.db"
    _seed(db)
    rep = s.run(db, horizons=(20,))
    assert rep["n_screening"] == 2
    assert rep["score_buckets"][20][">=90"]["n"] == 1
    assert rep["cap_buckets"][20][">=1000"]["n"] == 1
    assert rep["leader_rel"][20]["leader_n"] == 1
