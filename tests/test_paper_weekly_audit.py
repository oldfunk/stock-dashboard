"""周度审计（B3）纯函数：计划/成交匹配、费用、换手、渲染。"""
from __future__ import annotations

import json
import sqlite3

import pytest

from scripts.paper_weekly_audit import (
    load_mother_signals,
    plan_compliance,
    plan_stats,
    render,
    summarize,
)


def _plan(pid, day, actions, rejected=None, status="done"):
    return {"id": pid, "plan_date": day, "status": status,
            "plan_json": json.dumps({"actions": actions,
                                     "actions_rejected": rejected or []},
                                    ensure_ascii=False)}


def test_plan_stats_matches_same_day_direction():
    plans = [_plan(1, "2026-11-27", [
        {"action": "buy", "symbol": "000848", "volume": 100},
        {"action": "hold", "symbol": "000792", "volume": 0}])]
    fills = [{"symbol": "000848", "direction": 1,
              "timestamp": "2026-11-27T09:30:34", "price": 7.4,
              "volume": 100, "commission": 5.0}]
    st = plan_stats(plans, fills)
    assert st["planned"] == {"buy": 1, "sell": 0, "hold": 1}
    assert st["matched"] == 1
    assert st["compliance"] == 1.0


def test_plan_stats_counts_rejected_and_unmatched():
    plans = [_plan(2, "2026-11-24", [
        {"action": "sell", "symbol": "000426", "volume": 100}],
        rejected=[{"symbol": "601899", "action": "buy",
                   "reason": "买入理由", "reject_reason": "超买入区间"}])]
    st = plan_stats(plans, [])
    assert st["matched"] == 0 and st["compliance"] == 0.0
    assert st["rejected"][0]["reason"] == "超买入区间"


def test_plan_stats_ignores_superseded_and_pending_unmatched():
    plans = [_plan(1, "2026-11-20", [{"action": "buy", "symbol": "601899",
                                      "volume": 100}], status="superseded"),
             _plan(2, "2026-11-30", [{"action": "buy", "symbol": "000848",
                                      "volume": 100}], status="pending")]
    st = plan_stats(plans, [])
    assert st["planned"] == {"buy": 1, "sell": 0, "hold": 0}
    assert st["matched"] == 0
    assert st["compliance"] is None
    assert st["unmatched"] == []


def test_summarize_fees_turnover_nav():
    plans = [_plan(1, "2026-11-27", [
        {"action": "buy", "symbol": "000848", "volume": 100}])]
    fills = [{"symbol": "000848", "direction": 1,
              "timestamp": "2026-11-27T09:30:34", "price": 7.4,
              "volume": 100, "commission": 5.0, "stamp_duty": 0.0,
              "transfer_fee": 0.0074}]
    navs = [{"timestamp": "2026-11-20T15:00:00", "total_value": 100000.0},
            {"timestamp": "2026-11-27T15:00:00", "total_value": 101000.0}]
    s = summarize(plans, fills, navs)
    assert s["fills"] == 1 and s["buy_fills"] == 1
    assert s["fees"] == pytest.approx(5.01)
    assert s["turnover"] == pytest.approx(740.0)
    assert s["turnover_pct"] == pytest.approx(0.0074)
    assert s["nav_pct"] == pytest.approx(0.01)
    text = render(s, "2026-11-20", "2026-11-27")
    assert "买卖兑现率" in text and "NAV" in text


def _plan_asof(pid, day, asof, actions):
    return {"id": pid, "plan_date": day, "status": "done",
            "plan_json": json.dumps({"asof": asof, "actions": actions},
                                    ensure_ascii=False)}


def test_compliance_flags_sell_against_buy_and_pool_gap():
    plans = [_plan_asof(36, "2026-12-16", "2026-12-15", [
        {"action": "sell", "symbol": "002215",
         "reason": "母信号BUY且在区间，但今日已用1笔买入额度，选择清仓离场"},
        {"action": "hold", "symbol": "002648", "reason": "持有"},
    ])]
    signals = {
        "signals": {("2026-12-15", "002215"): "BUY",
                    ("2026-12-15", "002648"): "BUY",
                    ("2026-12-15", "600398"): "BUY"},
        "selected_buy": {"2026-12-15": {"002215", "002648", "600398"}},
    }
    comp = plan_compliance(plans, signals)
    assert comp["available"]
    assert comp["sell_count"] == 1
    assert comp["sells_against_mother"][0]["symbol"] == "002215"
    assert comp["pool_gap_count"] == 1
    assert comp["pool_buy_gaps"][0]["symbol"] == "600398"


def test_compliance_allows_avoid_and_stop_loss_sell():
    plans = [
        _plan_asof(1, "2026-12-16", "2026-12-15", [
            {"action": "sell", "symbol": "000792", "reason": "母信号AVOID，离场"}]),
        _plan_asof(2, "2026-12-16", "2026-12-15", [
            {"action": "sell", "symbol": "002215", "reason": "触发硬止损"}]),
    ]
    signals = {"signals": {("2026-12-15", "000792"): "AVOID",
                           ("2026-12-15", "002215"): "BUY"},
               "selected_buy": {"2026-12-15": {"002215"}}}
    comp = plan_compliance(plans, signals)
    assert comp["sell_count"] == 0


def test_load_mother_signals_reads_json_strategy(tmp_path):
    db = tmp_path / "mother.db"
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE screening_result (run_date TEXT, code TEXT, "
              "selected_for_ai INTEGER, ai_trade_strategy TEXT)")
    c.execute("INSERT INTO screening_result VALUES (?,?,?,?)",
              ("2026-12-15", "002215", 1, '{"signal":"BUY"}'))
    c.execute("INSERT INTO screening_result VALUES (?,?,?,?)",
              ("2026-12-15", "600398", 1, '{"signal":"BUY"}'))
    c.commit()
    c.close()
    got = load_mother_signals(db, {"2026-12-15"})
    assert got["signals"][("2026-12-15", "002215")] == "BUY"
    assert got["selected_buy"]["2026-12-15"] == {"002215", "600398"}


def test_render_includes_compliance_section():
    plans = [_plan_asof(36, "2026-12-16", "2026-12-15", [
        {"action": "sell", "symbol": "002215", "reason": "额度清仓"}])]
    signals = {"signals": {("2026-12-15", "002215"): "BUY"},
               "selected_buy": {"2026-12-15": {"002215"}}}
    comp = plan_compliance(plans, signals)
    s = summarize(plans, [], [], compliance=comp)
    text = render(s, "2026-12-14", "2026-12-18")
    assert "母信号合规" in text and "卖侧违背母信号" in text
