"""影子价值组合：T+1 执行、AVOID 卖出、费用/NAV。"""
from __future__ import annotations

import json

from paper_trading.strategy.shadow_value import simulate_shadow


def _panel():
    dates = [f"2026-01-0{i+1}" for i in range(6)]
    def bars(px):
        return [{"date": d, "open": px, "close": px} for d in dates]
    return {"available": True, "data": {"600519": bars(10.0),
                                        "000001": bars(20.0)}}


def _bench():
    return {"available": True,
            "data": [{"date": f"2026-01-0{i+1}", "close": 100.0}
                     for i in range(6)]}


def _row(day, code, signal, zone=None):
    return {"run_date": day, "code": code, "score": 80,
            "ai_trade_strategy": json.dumps({"signal": signal,
                                             "buy_zone": zone or ""})}


def test_shadow_t1_entry_and_avoid_exit():
    rows = [_row("2026-01-01", "600519", "BUY"),
            _row("2026-01-02", "000001", "BUY"),
            _row("2026-01-02", "600519", "AVOID")]
    out = simulate_shadow(screening_rows=rows, panel_block=_panel(),
                          bench_block=_bench(), initial_cash=100000.0,
                          max_positions=2, max_weight=0.5, hold_days=30,
                          entry_filter="none", min_ticket=1000.0,
                          slippage_fixed=0.0)
    assert out["available"] is True
    trades = out["trades"]
    buys = [t for t in trades if t["side"] == "buy"]
    sells = [t for t in trades if t["side"] == "sell"]
    assert buys[0]["date"] == "2026-01-02" and buys[0]["code"] == "600519"
    assert sells[0]["date"] == "2026-01-03" and sells[0]["code"] == "600519"
    assert any(t["code"] == "000001" and t["date"] == "2026-01-03"
               for t in buys)
    assert out["n_closed"] == 1
    assert out["win_rate"] is not None    # 同价买卖扣费后为负是预期的
    assert out["initial_cash"] == 100000.0
    assert out["final_nav"] > 0


def test_shadow_slippage_applies_to_both_sides():
    """滑点必须双边计：旧实现只加买入滑点，会系统性高估收益。"""
    rows = [_row("2026-01-01", "600519", "BUY"),
            _row("2026-01-02", "600519", "AVOID")]
    common = dict(screening_rows=rows, panel_block=_panel(), bench_block=_bench(),
                  initial_cash=100000.0, max_positions=1, max_weight=1.0,
                  hold_days=30, entry_filter="none", min_ticket=1000.0)
    no_slip = simulate_shadow(**common, slippage_fixed=0.0)
    slip = simulate_shadow(**common, slippage_fixed=0.5)
    sell0 = [t for t in no_slip["trades"] if t["side"] == "sell"][0]
    sell1 = [t for t in slip["trades"] if t["side"] == "sell"][0]
    assert sell1["price"] == round(sell0["price"] - 0.5, 2)
    assert sell1["pnl"] < sell0["pnl"]


def test_shadow_zone_filter_skips_out_of_zone():
    rows = [_row("2026-01-01", "600519", "BUY", "8-9")]
    out = simulate_shadow(screening_rows=rows, panel_block=_panel(),
                          bench_block=_bench(), initial_cash=100000.0,
                          max_positions=2, max_weight=0.5, hold_days=30,
                          entry_filter="zone", min_ticket=1000.0,
                          slippage_fixed=0.0)
    assert out["available"] is True
    assert not [t for t in out["trades"] if t["side"] == "buy"]
