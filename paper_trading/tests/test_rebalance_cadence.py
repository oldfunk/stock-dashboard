"""周频调仓（立项口径）回归：调仓日判定、执行闸、条件单闸。"""
from __future__ import annotations

import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

import paper_trading.cli as hb
from paper_trading.agent.loop import AgentConfig, AgentTrader
from paper_trading.models import Bar, Position
from paper_trading.strategy.cadence import (first_trading_day_of_week,
                                             is_rebalance_day)


def _bars(symbol="600519", end=date(2026, 12, 4), n=30, close=12.9):
    days = []
    d = end
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d)
        d -= timedelta(days=1)
    days.reverse()
    return [Bar(symbol=symbol,
                timestamp=datetime.combine(d, datetime.min.time()),
                open=close, high=close, low=close, close=close,
                volume=1_000_000) for d in days]


def _bridge(tmp_path):
    return hb.TradingBridge(data_db=str(tmp_path / "data.db"),
                            account_db=str(tmp_path / "acct.db"),
                            config_path="/nonexistent.yaml",
                            secrets_path=str(tmp_path / "s.json"))


def _config(**kw):
    base = dict(max_orders_per_run=3, max_order_value=20000.0,
                rebalance_enabled=True, rebalance_weekday=0,
                min_holding_days=10)
    base.update(kw)
    return AgentConfig(**base)


def test_cadence_first_trading_day_and_holiday():
    # 2026-12-07 周一；12-08 周二
    assert is_rebalance_day("2026-12-07", weekday=0)
    assert not is_rebalance_day("2026-12-08", weekday=0)
    # 周一休市 → 周二成为本周调仓日
    def open_days(d):
        return d.weekday() < 5 and d.isoformat() != "2026-12-07"
    assert not is_rebalance_day("2026-12-07", weekday=0, is_open=open_days)
    assert is_rebalance_day("2026-12-08", weekday=0, is_open=open_days)
    # 周五休市 → 回退到周四
    def fri_closed(d):
        return d.weekday() < 5 and d.isoformat() != "2026-12-11"
    assert is_rebalance_day("2026-12-10", weekday=4, is_open=fri_closed)
    assert not is_rebalance_day("2026-12-11", weekday=4, is_open=fri_closed)
    # 周末永远不是
    assert not is_rebalance_day("2026-12-12", weekday=0)
    assert first_trading_day_of_week("2026-12-13") == date(2026, 12, 7)


def test_buy_only_on_rebalance_day(tmp_path):
    b = _bridge(tmp_path)
    t = AgentTrader(b, _config())
    bars = _bars()
    action = {"action": "buy", "symbol": "600519", "volume": 100,
              "reason": "买", "basis": ["recent_closes"], "risk_stop": 8.0}
    args = dict(actions=[action], summary="", symbols=["600519"],
                all_bars={"600519": bars}, latest_prices={"600519": 12.9},
                cash=1_000_000.0, positions={}, nav_total=1_000_000.0,
                dry_run=True, mode="live", from_plan=True, plan_id=1)
    tue = t._execute_actions(now="2026-12-08T09:30:00", **args)
    assert "非周频调仓日" in tue["decisions"][0]["status"]
    mon = t._execute_actions(now="2026-12-07T09:30:00", **args)
    assert "试运行通过" in mon["decisions"][0]["status"]


def test_sell_rules_min_holding_and_non_rebalance(tmp_path, monkeypatch):
    b = _bridge(tmp_path)
    t = AgentTrader(b, _config())
    bars = _bars()
    pos = Position(symbol="600519", total_volume=100, available_volume=100,
                   avg_cost=10.0, last_update=datetime.now(),
                   entry_day="2026-12-03")
    monkeypatch.setattr(b.broker, "get_position",
                        lambda sym: pos if str(sym) == "600519" else None)

    def run(now, exit_type):
        return t._execute_actions(
            actions=[{"action": "sell", "symbol": "600519", "volume": 100,
                      "reason": "卖", "basis": ["recent_closes"],
                      "exit_type": exit_type}],
            summary="", symbols=["600519"], all_bars={"600519": bars},
            latest_prices={"600519": 12.9}, cash=0.0,
            positions={"600519": pos}, nav_total=1_000_000.0,
            dry_run=True, mode="live", now=now, from_plan=True, plan_id=1)

    # 周一调仓日，但持有才 2 个交易日 → 常规换股卖出被拒
    r = run("2026-12-07T09:30:00", "rebalance")
    assert "持有" in r["decisions"][0]["status"] and "< 10" in r["decisions"][0]["status"]
    # 硬止损不受持有期限制
    assert "试运行通过" in run("2026-12-07T09:30:00", "stop_loss")["decisions"][0]["status"]
    # 非调仓日：常规卖出被拒；止损可卖
    r2 = run("2026-12-08T09:30:00", "rebalance")
    assert "非周频调仓日" in r2["decisions"][0]["status"]
    assert "试运行通过" in run("2026-12-08T09:30:00", "stop_loss")["decisions"][0]["status"]


def test_arm_conditions_buy_blocked_on_non_rebalance(tmp_path, monkeypatch):
    b = _bridge(tmp_path)
    t = AgentTrader(b, _config())
    pos = Position(symbol="600519", total_volume=100, available_volume=100,
                   avg_cost=10.0, last_update=datetime.now(),
                   entry_day="2026-11-20")
    monkeypatch.setattr(b.broker, "get_all_positions", lambda: [pos])
    monkeypatch.setattr(b.broker, "get_position",
                        lambda sym: pos if str(sym) == "600519" else None)
    # 固定“今天”为周二：买入条件应拒，卖出条件应挂
    import paper_trading.agent.loop as loop_mod

    class _FixedDT(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 8, 9, 30)

    monkeypatch.setattr(loop_mod, "datetime", _FixedDT)
    exp = (datetime.now() + timedelta(days=3)).date().isoformat()
    buy = {"symbol": "000001", "side": "buy", "cond_type": "price_below",
           "cond_value": 10.0, "value": 9000, "expiry": exp,
           "note": "回踩", "source": "ai"}
    res = t._arm_conditions([buy])
    assert res["n_created"] == 0 and res["n_rejected"] == 1
    assert "非周频调仓日" in res["rejected"][0]["why"]
    sell = {"symbol": "600519", "side": "sell", "cond_type": "price_below",
            "cond_value": 9.5, "volume": 100, "expiry": exp,
            "note": "止损", "source": "ai"}
    res2 = t._arm_conditions([sell])
    assert res2["n_created"] == 1
