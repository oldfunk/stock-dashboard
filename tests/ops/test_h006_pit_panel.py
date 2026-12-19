"""H-006 Phase 1 PIT 快照面板测试（2026-12-19）。"""
import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest

from scripts import h006_pit_panel as panel


def _weekdays(start: date, end: date):
    d = start
    out = []
    while d <= end:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _make_db(path, cal, rebalance, target60):
    conn = sqlite3.connect(str(path))
    conn.executescript("""
        CREATE TABLE kline_daily (
            code TEXT, trade_date TEXT, close REAL, close_raw REAL,
            close_adj REAL, shares REAL, amount REAL
        );
        CREATE TABLE financial_history (
            stock_code TEXT, report_date TEXT, report_type TEXT, notice_date TEXT,
            roe REAL, gross_margin REAL, net_margin REAL, ocf_per_share REAL,
            debt_ratio REAL, revenue_growth REAL, profit_growth REAL,
            net_profit REAL, interest_coverage REAL, fcf REAL, roic REAL,
            eps REAL, total_assets REAL, total_equity REAL,
            net_operate_cashflow REAL, capex REAL
        );
        CREATE TABLE stock_snapshot (
            code TEXT, name TEXT, sector TEXT, is_st INTEGER
        );
        CREATE TABLE benchmark_daily (code TEXT, trade_date TEXT, close REAL);
        CREATE TABLE instrument (
            symbol TEXT, status TEXT, delist_date TEXT
        );
    """)
    # 交易日历从 2023-01-02 到 2026-07-31，足够 250 日回看/前瞻。
    for i, d in enumerate(cal):
        conn.execute("INSERT INTO benchmark_daily VALUES (?,?,?)",
                     ("sh000300", d, 100 + i * 0.01))
    conn.executemany("INSERT INTO stock_snapshot VALUES (?,?,?,?)", [
        ("AAA", "甲股", "制造业", 0),
        ("BBB", "乙股", "医药", 0),
        ("CCC", "丙股", "金融", 0),
    ])
    conn.executemany("INSERT INTO instrument VALUES (?,?,?)", [
        ("AAA", "active", None), ("BBB", "active", None),
        ("CCC", "st", None),
    ])
    idx = cal.index(rebalance)
    for code, base in (("AAA", 10.0), ("BBB", 20.0), ("CCC", 30.0)):
        for i, d in enumerate(cal):
            if code == "BBB" and d == target60:
                continue  # 目标日缺 bar → 前瞻收益 fail-closed NULL
            raw = base + i * 0.01
            adj = base + i * 0.02
            shares = None if (code == "CCC" and d == rebalance) else 1000.0
            conn.execute(
                "INSERT INTO kline_daily VALUES (?,?,?,?,?,?,?)",
                (code, d, raw, raw, adj, shares, 1_000_000.0))
    # AAA：同一 2024 年报两版本；asof 2025-06-02 应取 asof 前最后可见版本。
    def annual(code, rd, notice, roe, eps, eq, **kw):
        vals = {
            "gross_margin": 30.0, "net_margin": 10.0, "ocf_per_share": 1.0,
            "debt_ratio": 30.0, "revenue_growth": 10.0, "profit_growth": 8.0,
            "net_profit": 100.0, "interest_coverage": 5.0, "fcf": 80.0,
            "roic": 12.0, "total_assets": 10000.0,
            "net_operate_cashflow": 90.0, "capex": 10.0,
        }
        vals.update(kw)
        conn.execute(
            """INSERT INTO financial_history VALUES
               (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (code, rd, "A", notice, roe, vals["gross_margin"],
             vals["net_margin"], vals["ocf_per_share"], vals["debt_ratio"],
             vals["revenue_growth"], vals["profit_growth"],
             vals["net_profit"], vals["interest_coverage"], vals["fcf"],
             vals["roic"], eps, vals["total_assets"], eq,
             vals["net_operate_cashflow"], vals["capex"]))
    annual("AAA", "2023-12-31", "2024-04-01", 10.0, 0.4, 4000.0)
    annual("AAA", "2024-12-31", "2025-03-15", 12.0, 0.5, 5000.0)
    annual("AAA", "2024-12-31", "2025-05-01", 15.0, 0.6, 6000.0)
    annual("BBB", "2023-12-31", "2024-04-01", 8.0, 0.3, 3000.0)
    # BBB 2024 年报在再平衡日之后才披露 → 不得使用
    annual("BBB", "2024-12-31", "2025-06-10", 20.0, 0.9, 9000.0)
    annual("CCC", "2024-12-31", "2025-04-01", 11.0, 1.0, 7000.0)
    conn.commit()
    return conn, idx


def test_build_panel_pit_features_returns_and_manifest(tmp_path):
    db = tmp_path / "src.db"
    cal = _weekdays(date(2023, 1, 2), date(2026, 7, 31))
    rebalance = next(d for d in cal if d.startswith("2025-06-"))
    idx = cal.index(rebalance)
    target60 = cal[idx + 60]
    conn, idx = _make_db(db, cal, rebalance, target60)
    conn.close()

    out_dir = tmp_path / "snap"
    rep = panel.build_panel(db, out_dir, snapshot_id="p-test",
                            years=(2025,), horizons=(60, 120, 250))
    out = Path(rep["path"])
    assert out.exists() and out.name == "p-test.db"
    manifest = json.loads((out_dir / "p-test.manifest.json").read_text("utf-8"))
    assert manifest["sha256"] == rep["sha256"]
    assert manifest["tables"]["h006_panel_snapshot"] == 3
    assert rep["audit"]["source"]["delisted_codes_in_db"] == 0
    assert rep["audit"]["source"]["survivorship_bias"] is True
    assert any("退市" in x for x in rep["audit"]["limitations"])

    c = sqlite3.connect(str(out))
    c.row_factory = sqlite3.Row
    rows = {r["code"]: dict(r) for r in c.execute(
        "SELECT * FROM h006_panel_snapshot")}
    assert set(rows) == {"AAA", "BBB", "CCC"}
    a = rows["AAA"]
    assert a["report_date"] == "2024-12-31"
    assert a["notice_date"] == "2025-05-01"     # 取 asof 前最后版本
    assert a["roe"] == 15.0 and a["eps"] == 0.6
    assert a["price_raw"] == pytest.approx(10.0 + idx * 0.01)
    assert a["market_cap"] == pytest.approx(a["price_raw"] * 1000.0)
    assert a["ep"] == pytest.approx(0.6 / a["price_raw"])
    assert a["bp"] == pytest.approx(6000.0 / a["market_cap"])
    assert a["bar_coverage_250d"] == 1.0
    assert a["fwd_ret_60"] == pytest.approx(
        (10.0 + (idx + 60) * 0.02) / (10.0 + idx * 0.02) - 1.0, abs=1e-6)
    assert a["entry_limit_like"] == 0

    b = rows["BBB"]
    assert b["report_date"] == "2023-12-31"     # 2024 年报披露在 asof 之后
    assert b["roe"] == 8.0 and b["eps"] == 0.3
    assert b["fwd_ret_60"] is None              # 目标日缺 bar fail-closed
    assert b["fwd_ret_120"] is not None

    c_row = rows["CCC"]
    assert c_row["market_cap"] is None and c_row["log_cap"] is None
    assert c_row["bp"] is None and c_row["ep"] is not None
    assert c_row["fwd_ret_60"] is not None

    audit = json.loads(c.execute(
        "SELECT value_json FROM h006_panel_audit WHERE metric=?",
        ("audit",)).fetchone()[0])
    assert audit["by_year"]["2025"]["rows"] == 3
    assert audit["by_year"]["2025"]["fwd_60"] == 2
    assert audit["coverage"]["market_cap"]["pct"] == 66.67
    bench = dict(c.execute(
        "SELECT horizon, hs300_fwd_ret FROM h006_panel_benchmark").fetchall())
    assert set(bench) == {60, 120, 250}
    assert bench[60] is not None
    c.close()

    with pytest.raises(FileExistsError):
        panel.build_panel(db, out_dir, snapshot_id="p-test", years=(2025,))
