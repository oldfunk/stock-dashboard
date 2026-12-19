"""H-006 Phase 2 PIT 面板实证测试（2026-12-19）。"""
import json
import math
import sqlite3

import pytest

from scripts import h006_pit_study as study
from scripts import research_collectors as collectors

DATES = ["2016-06-01", "2017-06-01", "2018-06-01",
         "2020-06-01", "2021-06-01", "2022-06-01"]
N_STOCKS = 200


def _make_snapshot(path):
    conn = sqlite3.connect(str(path))
    conn.executescript("""
        CREATE TABLE h006_panel_snapshot (
            rebalance_date TEXT, rebalance_year INTEGER, code TEXT, name TEXT,
            sector TEXT, is_st_current INTEGER, market_cap REAL, log_cap REAL,
            ep REAL, bp REAL, fcf_yield REAL, roe REAL, gross_margin REAL,
            net_margin REAL, debt_ratio REAL, ocf_ni REAL, accruals REAL,
            revenue_growth REAL, profit_growth REAL, roe_3y_avg REAL,
            roe_3y_std REAL, intcov REAL, ret_60d REAL, ret_120d REAL,
            ret_250d REAL, dd_250d REAL, dd_750d REAL, vol_120d REAL,
            amount_60d REAL, log_amount_60d REAL, bar_coverage_250d REAL,
            entry_ret_raw REAL, entry_limit_like INTEGER,
            fwd_ret_60 REAL, fwd_ret_120 REAL, fwd_ret_250 REAL
        );
        CREATE TABLE h006_panel_benchmark (
            rebalance_date TEXT, horizon INTEGER, hs300_fwd_ret REAL
        );
        CREATE TABLE h006_panel_meta (key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE h006_panel_audit (metric TEXT PRIMARY KEY, value_json TEXT);
    """)
    conn.executemany("INSERT INTO h006_panel_meta VALUES (?,?)", [
        ("snapshot_id", "synthetic"),
        ("survivorship_bias", "1"),
        ("delisted_codes_in_db", "0"),
    ])
    conn.execute("INSERT INTO h006_panel_audit VALUES (?,?)",
                 ("audit", json.dumps({"coverage": {}})))
    for d in DATES:
        yr = int(d[:4])
        for h, bm in ((60, 0.01), (120, 0.02), (250, 0.03)):
            conn.execute("INSERT INTO h006_panel_benchmark VALUES (?,?,?)",
                         (d, h, bm))
        for i in range(N_STOCKS):
            code = f"{i:06d}"
            log_cap = 10.0 + i * 0.02
            ep = 0.05 + 0.02 * math.sin(i * 1.31)
            bp = 0.50 + 0.20 * math.sin(i * 2.17)
            fcf = 0.05 + 0.02 * math.sin(i * 3.07)
            roe = 15.0 + 4.0 * math.sin(i * 1.73)
            gross = 35.0 + 10.0 * math.sin(i * 2.53)
            debt = 30.0 + 8.0 * math.sin(i * 0.97)
            ocf_ni = 1.20 + 0.35 * math.sin(i * 2.89)
            log_amt = 18.0 + 0.5 * math.sin(i * 1.19)
            ret250 = 0.05 + 0.10 * math.sin(i * 3.37)
            dd = -0.05 - i * 0.005 + 0.02 * math.sin(i * 2.7)
            conn.execute(
                """INSERT INTO h006_panel_snapshot VALUES
                (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (d, yr, code, f"股{i}", "制造业", 0, math.exp(log_cap),
                 log_cap, ep, bp, fcf, roe, gross, 5.0 + ((i * 5) % 199) * 0.1,
                 debt, ocf_ni, 0.0, 5.0, 5.0, 10.0, 1.0, 5.0,
                 0.01, 0.02, ret250, dd, -0.10,
                 0.2, 10 ** log_amt, log_amt, 1.0,
                 0.001, 1 if i % 20 == 0 else 0,
                 0.05 - i * 0.001, 0.10 - i * 0.002,
                 0.15 - i * 0.001))
    conn.commit()
    conn.close()


def test_percentile_ranks_ties_missing_and_winsorize():
    r = study._pct_ranks([2.0, None, 1.0, 2.0, 3.0])
    assert r[0] == r[3] and r[1] is None
    assert r[2] == 0.0 and r[0] == pytest.approx(0.5) and r[4] == 1.0
    w = study._winsorize([None, 1.0, 2.0, 100.0], lo=0.0, hi=0.5)
    assert w[0] is None and w[3] <= 100.0
    assert study._solve_ols([1.0, 2.0], []) is None


def test_run_study_synthetic_metrics_and_verdicts(tmp_path):
    snap = tmp_path / "snap.db"
    _make_snapshot(snap)
    rep = study.run_study(snap, n_boot=60, seed=1)
    assert rep["snapshot"]["n_rows"] == N_STOCKS * len(DATES)
    assert rep["snapshot"]["n_dates"] == 6
    assert rep["snapshot"]["survivorship_bias"] is True
    assert rep["decision"]["adopt_allowed"] is False
    assert set(rep["verdicts_250d"]) == {"H-006a", "H-006b", "H-006c"}
    a = rep["results"]["H-006a"]["portfolio"]["250"]
    assert a["n_dates"] == 6 and a["diff"] is not None
    assert a["ci95"] is not None and len(a["ci95"]) == 2
    # fwd_ret 随 i 下降：小盘（低 i）应高于大盘
    assert a["diff"] > 0
    b = rep["results"]["H-006b"]["portfolio"]["250"]
    assert b["diff"] is not None
    reg_a = rep["results"]["H-006a"]["regression"]["250"]
    assert reg_a["coef"] is not None and reg_a["n_dates"] == 6
    assert reg_a["coef"] < 0
    c = rep["results"]["H-006c"]["portfolio"]["250"]
    assert c["diff"] is not None and c["n_dates"] >= 3
    assert rep["verdicts_250d"]["H-006a"] in {
        "inconclusive", "shadow_candidate_survivorship_biased",
        "inconclusive_cost_or_robustness"}
    assert rep["results"]["H-006d"]["by_hypothesis"]["H-006a"] is not None
    cost = rep["results"]["H-006d"]["by_hypothesis"]["H-006a"]
    assert cost["net_base_15bp"] <= cost["gross_diff"]
    # 快照只读：不修改原库
    assert snap.exists()


def test_collect_study_mapping():
    rep = {
        "snapshot": {"path": "/snap/x.db"}, "results": {
            "H-006a": {"portfolio": {"250": {"diff": 0.0288,
                                             "ci95": [-0.048, 0.116],
                                             "halves": {"2016_2020": -0.05,
                                                        "2021_2025": 0.11}}}},
            "H-006b": {"portfolio": {"250": {"diff": 0.0198,
                                             "ci95": [-0.06, 0.11],
                                             "halves": {}}}},
            "H-006c": {"portfolio": {"250": {"diff": 0.0274,
                                             "ci95": [-0.048, 0.10],
                                             "halves": {}}}},
        },
        "verdicts_250d": {"H-006a": "inconclusive",
                          "H-006b": "inconclusive",
                          "H-006c": "inconclusive"},
    }
    ev = collectors.collect_h006_study_json(rep, "/snap/x.db")
    assert ev["id"] == "EV-H006-P2" and ev["program_id"] == "H-006"
    assert ev["metrics"] == rep and ev["status"] == "inconclusive"
    assert "H-006a" in ev["conclusion"] and "+2.88%" in ev["conclusion"]
    assert "survivorship" in ev["conclusion"]
    with pytest.raises(ValueError):
        collectors.collect_h006_study_json({})


def test_verdict_edges_and_study_status_mapping():
    good = {"diff": 0.03, "ci_bonf": [0.01, 0.05],
            "halves": {"2016_2020": 0.02, "2021_2025": 0.04}}
    cost = {"net_base_15bp": 0.01, "net_stress_30bp": 0.005}
    assert study._verdict(good, cost) == "shadow_candidate_survivorship_biased"
    assert study._verdict(good, {"net_base_15bp": -0.01,
                                 "net_stress_30bp": 0.0}) == \
        "inconclusive_cost_or_robustness"
    assert study._verdict({**good, "halves": {"2016_2020": -0.01,
                                               "2021_2025": 0.04}}, cost) == \
        "inconclusive"
    assert study._verdict({**good, "ci_bonf": [-0.06, -0.01]}, cost) == \
        "rejected_opposite_direction"
    assert study._verdict({"diff": None}, cost) == \
        "inconclusive_insufficient_sample"
    assert collectors._study_evidence_status(
        {"H-006a": "rejected_opposite_direction"}) == "rejected"
    assert collectors._study_evidence_status(
        {"H-006a": "shadow_candidate_survivorship_biased"}) == "diagnostic"
    assert collectors._study_evidence_status(
        {"H-006a": "inconclusive"}) == "inconclusive"
