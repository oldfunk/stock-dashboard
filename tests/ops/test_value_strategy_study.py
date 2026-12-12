"""H-003 初步研究脚本：前瞻收益/分组（2026-12-12）。"""
import sqlite3
from datetime import date, timedelta

import pytest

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
    # 无 stock_snapshot 表时行业中性 fail-closed，不抛错
    assert rep["neutralized"][20]["n"] == 0
    assert rep["neutralized"][20]["score_beta_per_sd"] is None


def test_industry_neutral_beta_uses_sector_and_cap(tmp_path):
    db = tmp_path / "study_sector.db"
    c = sqlite3.connect(db)
    c.execute("create table screening_result (run_id text, run_date text, "
              "code text, name text, score real, market_cap real, "
              "selected_for_ai integer)")
    c.execute("create table stock_snapshot (code text, sector text)")
    c.execute("create table kline_daily (code text, trade_date text, "
              "close_adj real, close real)")
    c.execute("create table benchmark_daily (code text, trade_date text, close real)")
    rows = [
        ("000001", "A", 90, 1000, 0.10),
        ("000002", "A", 80, 400, 0.07),
        ("000003", "A", 70, 200, 0.04),
        ("000004", "B", 85, 800, 0.09),
        ("000005", "B", 75, 300, 0.06),
        ("000006", "B", 65, 150, 0.03),
    ]
    d0 = date(2026, 1, 1)
    for code, sector, score, cap, rate in rows:
        c.execute("insert into screening_result values "
                  "('r1','2026-01-05',?,'x',?,?,1)", (code, score, cap))
        c.execute("insert into stock_snapshot values (?,?)", (code, sector))
        for i in range(40):
            d = (d0 + timedelta(days=i)).isoformat()
            c.execute("insert into kline_daily values (?,?,?,?)",
                      (code, d, 10.0 * (1 + rate) ** i, 10.0 * (1 + rate) ** i))
    for i in range(40):
        d = (d0 + timedelta(days=i)).isoformat()
        c.execute("insert into benchmark_daily values ('sh000300',?,?)",
                  (d, 100.0 + i * 0.01))
    c.commit()
    c.close()

    rep = s.run(db, horizons=(20,))
    nt = rep["neutralized"][20]
    assert nt["n"] == 6
    assert nt["sectors"] == 2
    assert nt["score_beta_per_sd"] is not None
    assert rep["price_end"] == "2026-02-09"
    # 单一 run_date 不做聚类 bootstrap；date FE 也没有组内变化
    assert nt["score_ci95"] is None
    assert rep["neutralized_date_fe"][20]["score_beta_per_sd"] is None


def test_solve_ols_recovers_coefficients():
    y = [2 * a - 1 * b for a, b in ((1, 2), (2, 1), (3, 4), (4, 3))]
    cols = [[1, 2, 3, 4], [2, 1, 4, 3]]
    beta = s._solve_ols(y, cols)
    assert beta[0] == pytest.approx(2.0)
    assert beta[1] == pytest.approx(-1.0)


def test_neutral_buckets_recovers_effects():
    import math
    import statistics

    effects = {"<70": 0.0, "70-80": 0.01, "80-90": -0.05, ">=90": 0.02}
    scores = {"<70": 60, "70-80": 75, "80-90": 85, ">=90": 95}
    rows = []
    for di, day in enumerate(("2026-01-05", "2026-02-02", "2026-03-02")):
        for si, sector in enumerate(("A", "B")):
            for bi, (label, effect) in enumerate(effects.items()):
                for j in range(2):
                    cap = 100 + 10 * ((bi * 7 + di * 3 + si * 5 + j) % 11)
                    y = effect + 0.01 * di + 0.02 * si \
                        + 0.001 * ((bi + j) % 3)
                    rows.append({"run_date": day, "sector": sector,
                                 "score": scores[label],
                                 "market_cap": cap, "excess_20": y})
    cap_sd = statistics.pstdev(
        [math.log(r["market_cap"]) for r in rows])
    fit = s._neutral_buckets(rows, 20, cap_sd, date_fe=True)
    assert fit["labels"] == ["70-80", "80-90", ">=90"]
    assert fit["coef"]["80-90"] == pytest.approx(-0.05, abs=0.005)
    assert fit["coef"]["70-80"] == pytest.approx(0.01, abs=0.005)


def test_date_fixed_effect_uses_within_run_variation():
    import math
    import statistics

    rows = []
    for d, base in (("2026-01-05", 0.0), ("2026-02-02", 0.1),
                    ("2026-03-02", -0.1)):
        for sector in ("A", "B"):
            for score, cap, y in ((90, 1000, 0.02), (80, 400, 0.03),
                                  (70, 200, 0.01), (60, 100, 0.04)):
                rows.append({"run_date": d, "sector": sector, "score": score,
                             "market_cap": cap, "excess_20": base + y})
    score_sd = statistics.pstdev([r["score"] for r in rows])
    cap_sd = statistics.pstdev(
        [math.log(r["market_cap"]) for r in rows])
    beta, n, sectors, dates = s._neutral_beta(
        rows, 20, score_sd, cap_sd, date_fe=True)
    assert (n, sectors, dates) == (24, 2, 3)
    assert beta is not None
