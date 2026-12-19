"""H-006 Phase 0 漏斗诊断测试（2026-12-19）。"""
import json
import sqlite3

from scripts import h006_funnel_diagnostics as h
from src.screener.value_screener import ValueScreener

CFG = {
    "screener": {
        "conditions": {
            "max_pe": 20, "min_pe": 3, "max_pb": 3.5,
            "min_roe": 5, "min_revenue_growth": 0,
            "min_profit_growth": 0, "max_debt_ratio": 65,
            "min_market_cap": 30, "max_market_cap": 50000,
        },
        "exclude_st": True,
    }
}


def base_row(**overrides):
    row = {
        "code": "000001", "name": "测试股", "is_st": 0,
        "pe": 10.0, "pb": 1.5, "market_cap": 100.0,
        "current_price": 10.0, "roe": 12.0,
        "roe_5y_avg": 12.0, "roe_10y_avg": 12.0, "roe_5y_count": 5,
        "revenue_growth": 10.0, "profit_growth": 10.0,
        "debt_ratio": 30.0, "gross_margin": 30.0,
        "gross_margin_5y_avg": 30.0,
        "net_margin_5y_avg": 10.0, "net_margin_10y_avg": 10.0,
        "ocf_per_share": 1.0, "ocf_positive_years": 5,
        "ocf_latest": 1.0, "ocf_5y_trend": 1,
        "ocf_5y_sum": 100.0, "net_profit_5y_sum": 100.0,
        "intcov_5y_avg": 5.0, "fcf_5y_sum": 1_000_000_000.0,
        "share_dilution_5y": 0.0, "data_years": "2016-2025",
        "sector": "制造业",
    }
    row.update(overrides)
    return row


def test_gate_attribution_matches_production_screener():
    screener = ValueScreener(CFG)
    cases = [
        ({}, None),
        ({"is_st": 1}, "ST"),
        ({"pe": 25}, "PE"),
        ({"roe": 4}, "ROE_CURRENT"),
        ({"roe_10y_avg": 5, "roe_5y_avg": 5}, "ROE_LONG"),
        ({"ocf_per_share": -0.1, "gross_margin": 20,
          "revenue_growth": 5}, "OCF_PROXY"),
        ({"ocf_positive_years": 1}, "OCF_POS_YEARS"),
        ({"ocf_5y_sum": 50, "gross_margin": 20,
          "revenue_growth": 5}, "OCF_NI"),
        ({"net_margin_10y_avg": 2, "net_margin_5y_avg": 2,
          "gross_margin": 20, "revenue_growth": 5}, "NET_MARGIN"),
        ({"gross_margin_5y_avg": 10, "gross_margin": 10,
          "roe": 10}, "GROSS_MARGIN"),
        ({"revenue_growth": -1}, "REV_GROWTH"),
        ({"profit_growth": -1}, "PROFIT_GROWTH"),
        ({"debt_ratio": 70}, "DEBT"),
        ({"intcov_5y_avg": 1}, "INTCOV"),
        ({"fcf_5y_sum": -200_000_000}, "FCF"),
        ({"share_dilution_5y": 25}, "DILUTION"),
        ({"market_cap": 20}, "MARKET_CAP"),
        ({"pb": 4}, "PB"),
    ]
    for overrides, expected in cases:
        row = base_row(**overrides)
        ok, fail = h.evaluate_gates(row, CFG)
        prod_ok = bool(screener.check_criteria(dict(row)))
        assert ok is prod_ok, (overrides, ok, prod_ok)
        assert fail == expected, (overrides, fail, expected)


def test_match_report_prefers_same_period_over_latest():
    reports = [
        {"report_date": "2026-09-30", "roe": 19.92,
         "revenue_growth": 103.2, "profit_growth": 2446.71,
         "gross_margin": 35.54, "ocf_per_share": 1.74},
        {"report_date": "2026-03-31", "roe": 8.19,
         "revenue_growth": 89.62, "profit_growth": 1471.98,
         "gross_margin": 46.99, "ocf_per_share": -0.22},
    ]
    snap = {"roe": 8.19, "revenue_growth": 89.62,
            "profit_growth": 1471.98}
    got = h._match_report(snap, reports)
    assert got["report_date"] == "2026-03-31"
    assert h._match_report({"roe": None}, reports)["report_date"] == "2026-09-30"
    assert h._match_report({}, []) == {}


def test_run_diagnostics_end_to_end(tmp_path):
    db = tmp_path / "fixture.db"
    conn = sqlite3.connect(db)
    conn.executescript("""
        CREATE TABLE stock_snapshot (
            code TEXT PRIMARY KEY, name TEXT, sector TEXT,
            pe REAL, pe_ttm REAL, pb REAL, market_cap REAL,
            current_price REAL, roe REAL, revenue_growth REAL,
            profit_growth REAL, debt_ratio REAL, is_st INTEGER,
            snapshot_date TEXT
        );
        CREATE TABLE financial_summary (
            stock_code TEXT PRIMARY KEY, roe_5y_avg REAL, roe_5y_count INTEGER,
            gross_margin_5y_avg REAL, net_margin_5y_avg REAL,
            ocf_5y_trend INTEGER, ocf_latest REAL, ocf_positive_years INTEGER,
            debt_ratio_latest REAL, data_years TEXT, roe_10y_avg REAL,
            net_margin_10y_avg REAL, ocf_5y_sum REAL,
            net_profit_5y_sum REAL, fcf_5y_sum REAL,
            share_dilution_5y REAL, intcov_5y_avg REAL
        );
        CREATE TABLE financial_history (
            stock_code TEXT, report_date TEXT, report_type TEXT,
            notice_date TEXT, roe REAL, gross_margin REAL, net_margin REAL,
            ocf_per_share REAL, revenue_growth REAL, profit_growth REAL,
            debt_ratio REAL
        );
        CREATE TABLE screening_result (
            run_id TEXT, run_date TEXT, code TEXT, name TEXT,
            score REAL, market_cap REAL, selected_for_ai INTEGER
        );
        CREATE TABLE instrument (
            symbol TEXT, status TEXT, delist_date TEXT
        );
        CREATE TABLE kline_daily (code TEXT, trade_date TEXT);
        CREATE TABLE daily_close (code TEXT, trade_date TEXT);
    """)
    for i, (code, cap, debt) in enumerate([
            ("000001", 60.0, 30.0), ("000002", 150.0, 70.0),
            ("000003", 400.0, 30.0)]):
        conn.execute(
            "INSERT INTO stock_snapshot VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (code, f"股{i}", "制造业", 10.0, None, 1.5, cap, 10.0, 12.0,
             10.0, 10.0, debt, 0, "2026-12-18"))
        conn.execute(
            "INSERT INTO financial_summary VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (code, 12.0, 5, 30.0, 10.0, 1, 1.0, 5, 30.0, "2016-2025",
             12.0, 10.0, 100.0, 100.0, 1_000_000_000.0, 0.0, 5.0))
        conn.execute(
            "INSERT INTO financial_history VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (code, "2026-03-31", "Q", "2026-04-28", 12.0, 30.0, 10.0,
             1.0, 10.0, 10.0, 30.0))
    # 旧快照行不计入当日漏斗
    conn.execute(
        "INSERT INTO stock_snapshot VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("000009", "旧股", "制造业", 10.0, None, 1.5, 80.0, 10.0, 12.0,
         10.0, 10.0, 20.0, 0, "2026-07-09"))
    conn.execute(
        "INSERT INTO screening_result VALUES (?,?,?,?,?,?,?)",
        ("r1", "2026-12-18", "000001", "股0", 80.0, 60.0, 1))
    conn.execute(
        "INSERT INTO screening_result VALUES (?,?,?,?,?,?,?)",
        ("r1", "2026-12-18", "000003", "股2", 70.0, 400.0, 1))
    conn.execute("INSERT INTO instrument VALUES ('000001','active',NULL)")
    conn.execute("INSERT INTO kline_daily VALUES ('000001','2026-12-18')")
    conn.execute("INSERT INTO daily_close VALUES ('000001','2026-12-18')")
    conn.commit()
    conn.close()

    rep = h.run_diagnostics(db, asof="2026-12-18", config=CFG)
    assert rep["fresh_snapshot_rows"] == 3
    assert rep["prefilter_passers"] == 3
    assert rep["funnel"]["passed"] == 2
    assert rep["validation"]["exact"] is True
    assert rep["funnel"]["by_cap_bucket"]["30-100"]["passed"] == 1
    assert rep["funnel"]["by_cap_bucket"]["100-300"]["first_failure"] == {"DEBT": 1}
    assert rep["data_readiness"]["stock_snapshot"]["stale_rows"] == 1
    assert rep["vintage"]["matched_report_dates_top"] == [("2026-03-31", 3)]
    assert rep["vintage"]["latest_field_sensitivity"]["passed"] == 3
    assert rep["vintage"]["latest_field_sensitivity"]["overlap_with_production"] == 2
    assert rep["vintage"]["latest_field_sensitivity"]["new_passers"] == 1
    assert rep["ledger"]["rows"] == 2
    assert rep["ledger"]["score_cap_pearson"] is None
    json.dumps(rep, ensure_ascii=False)
    text = h.format_report(rep)
    assert "2026-12-18" in text
    assert "exact=True" in text
    assert "30-100" in text
    assert "报告期" in text
