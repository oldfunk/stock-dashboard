"""清仓安全：买入侧限额/熔断不得拦住卖出。

对应 `docs/liquidation-safety.md` 的 P1 回归：单笔金额（v0.12.26）之外，
单轮笔数、require_basis、账户熔断、引擎/条件单预算都要分买卖侧。
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from paper_trading.agent import AgentConfig, AgentTrader  # noqa: E402
from paper_trading.engine.conditional import ConditionalOrders  # noqa: E402
from paper_trading.engine.rules import Intent  # noqa: E402
from paper_trading.engine.sell_slicing import sell_slice_plan  # noqa: E402
from paper_trading.integration.rq_engine.queue import (  # noqa: E402
    enqueue, pending, resolve_outcomes)
from paper_trading.risk.risk_manager import RiskManager  # noqa: E402
from paper_trading.engine.runner import ConditionRunner, EngineRunner  # noqa: E402
from paper_trading.engine.state import EngineState  # noqa: E402
from paper_trading.models import Bar, Order, OrderType, Position, TradingConfig  # noqa: E402


def _bridge(tmp_path):
    import paper_trading.cli as hb

    b = hb.TradingBridge(
        data_db=str(tmp_path / "data.db"),
        account_db=str(tmp_path / "account.db"),
        config=TradingConfig(initial_cash=100000.0),
        config_path=str(tmp_path / "missing_config.yaml"))
    b.data_db.upsert_bars([
        Bar(symbol="600519", timestamp=datetime(2024, 1, 1) + timedelta(days=i),
            open=12.9, high=13.0, low=12.8, close=12.9, volume=10000)
        for i in range(30)])
    return b


def _bars(sym="600519"):
    return [Bar(symbol=sym, timestamp=datetime(2024, 1, 1) + timedelta(days=i),
                open=12.9, high=13.0, low=12.8, close=12.9, volume=10000)
            for i in range(30)]


def _pos(sym="600519", volume=1000):
    return Position(symbol=sym, total_volume=volume,
                    available_volume=volume, avg_cost=12.0,
                    last_update=datetime.now())


# ---------------- G2-6：NAV% 单笔买入上限 ----------------

def test_buy_order_cap_scales_with_nav_and_keeps_guardrails():
    rm = RiskManager(max_single_order_value=500000.0,
                     max_single_order_pct_nav=0.05,
                     max_single_order_floor=5000.0,
                     max_single_order_ceiling=500000.0)
    assert rm.buy_order_cap(100000.0) == 5000.0       # floor
    assert rm.buy_order_cap(1000000.0) == 50000.0     # 5%
    assert rm.buy_order_cap(20000000.0) == 500000.0   # ceiling
    # 旧口径：pct=0 时保持固定上限
    old = RiskManager(max_single_order_value=30000.0)
    assert old.buy_order_cap(1000000.0) == 30000.0


# ---------------- G2-7：卖出切片 ----------------

def test_sell_slice_plan_sums_to_total_and_staggers():
    plan = sell_slice_plan(1000, adv=1000.0, participation=0.1,
                           interval_min=5)
    assert sum(v for v, _ in plan) == 1000
    assert len(plan) == 10
    assert [o for _, o in plan] == [i * 5 for i in range(10)]
    # 不启用/无 ADV：保持整单
    assert sell_slice_plan(1000, 0.0, 0.1) == [(1000, 0)]
    assert sell_slice_plan(1000, 1000.0, 0.0) == [(1000, 0)]
    # 零量/破整手
    assert sell_slice_plan(0, 1000.0, 0.1) == []
    assert sell_slice_plan(150, 1000.0, 0.1) == [(100, 0)]


def test_queue_pending_respects_not_before():
    import tempfile
    db = str(Path(tempfile.mkdtemp()) / "q.db")
    b1 = enqueue(db, "600519", "sell", 100, detail={"x": 1},
                 not_before="2026-12-07T09:40:00", dedupe=False)
    b2 = enqueue(db, "600519", "sell", 100, detail={"x": 2},
                 not_before="2026-12-07T09:30:00", dedupe=False)
    due = pending(db, now="2026-12-07T09:31:00")
    assert [x["biz_id"] for x in due] == [b2]
    later = pending(db, now="2026-12-07T09:41:00")
    assert {x["biz_id"] for x in later} == {b1, b2}


def test_rq_outcome_carries_strategy(tmp_path):
    import tempfile
    db = str(Path(tempfile.mkdtemp()) / "q.db")
    enqueue(db, "600519", "sell", 100, detail={"strategy": "ai"})
    intents = pending(db)
    out = resolve_outcomes(
        intents,
        [{"biz_id": "p1", "order_id": 7, "symbol": "600519",
          "side": "SELL", "volume": 100, "price": 10.0}],
        [], [], set())
    assert out["updates"][0]["result"]["strategy"] == "ai"


def test_agent_sell_slices_enqueue_with_delays(tmp_path, monkeypatch):
    b = _bridge(tmp_path)
    # 日线量 10000：10% = 1000，卖 2000 → 2 片
    bars = [Bar(symbol="600519",
                timestamp=datetime(2024, 1, 1) + timedelta(days=i),
                open=12.9, high=13.0, low=12.8, close=12.9,
                volume=10000) for i in range(30)]
    t = AgentTrader(b, AgentConfig(max_orders_per_run=3,
                                   max_order_value=20000.0,
                                   sell_participation=0.1,
                                   sell_slice_interval_min=5,
                                   picks_enabled=False))
    monkeypatch.setattr(t, "_executor_of", lambda: "rqalpha")
    res = t._execute_actions(
        actions=[{"action": "sell", "symbol": "600519", "volume": 2000,
                  "price": None, "reason": "清仓"}],
        summary="", symbols=["600519"], all_bars={"600519": bars},
        latest_prices={"600519": 12.9}, cash=1000.0,
        positions={"600519": _pos(volume=2000)}, nav_total=100000.0,
        dry_run=False, mode="live", now="2026-12-07T09:30:00",
        from_plan=True)
    rec = res["decisions"][0]
    assert rec.get("queued_rq") and len(rec.get("sell_slices") or []) == 2, rec
    assert sum(x["volume"] for x in rec["sell_slices"]) == 2000
    due = pending(b.broker.db_path, now="2026-12-07T09:31:00")
    assert len(due) == 1
    later = pending(b.broker.db_path, now="2026-12-07T09:36:00")
    assert len(later) == 2


# ---------------- Agent 执行层 ----------------

def test_sell_not_blocked_by_single_run_buy_cap(tmp_path):
    b = _bridge(tmp_path)
    t = AgentTrader(b, AgentConfig(max_orders_per_run=3,
                                   max_order_value=20000.0,
                                   picks_enabled=False))
    syms = ["600519", "000001", "000002", "000003"]
    positions = {s: _pos(s) for s in syms}
    actions = [{"action": "sell", "symbol": s, "volume": 100,
                "price": None, "reason": "清仓"} for s in syms]
    res = t._execute_actions(
        actions=actions, summary="", symbols=syms,
        all_bars={s: _bars(s) for s in syms},
        latest_prices={s: 12.9 for s in syms},
        cash=1000.0, positions=positions, nav_total=100000.0,
        dry_run=True, mode="live", now=datetime.now().isoformat(),
        from_plan=True)
    sells = [d for d in res["decisions"] if d["action"] == "sell"]
    assert len(sells) == 4
    assert all(d["status"] == "试运行通过（未下单）" for d in sells), sells


def test_sell_not_blocked_by_require_basis_but_buy_is(tmp_path):
    b = _bridge(tmp_path)
    t = AgentTrader(b, AgentConfig(require_basis=True, max_orders_per_run=3,
                                   max_order_value=20000.0,
                                   picks_enabled=False))
    res = t._execute_actions(
        actions=[
            {"action": "sell", "symbol": "600519", "volume": 100,
             "price": None, "reason": "清仓"},
            {"action": "buy", "symbol": "600519", "volume": 100,
             "price": None, "reason": "缺 basis"},
        ],
        summary="", symbols=["600519"], all_bars={"600519": _bars()},
        latest_prices={"600519": 12.9}, cash=100000.0,
        positions={"600519": _pos()}, nav_total=100000.0,
        dry_run=True, mode="live", now=datetime.now().isoformat(),
        from_plan=True)
    by_action = {d["action"]: d for d in res["decisions"]}
    assert by_action["sell"]["status"] == "试运行通过（未下单）", by_action
    assert "缺 basis" in by_action["buy"]["status"]


def test_buy_halt_reason_keeps_sell_only(tmp_path):
    b = _bridge(tmp_path)
    t = AgentTrader(b, AgentConfig(max_orders_per_run=3,
                                   max_order_value=20000.0,
                                   picks_enabled=False))
    res = t._execute_actions(
        actions=[
            {"action": "sell", "symbol": "600519", "volume": 100,
             "price": None, "reason": "止损"},
            {"action": "buy", "symbol": "600519", "volume": 100,
             "price": None, "reason": "抄底"},
        ],
        summary="", symbols=["600519"], all_bars={"600519": _bars()},
        latest_prices={"600519": 12.9}, cash=100000.0,
        positions={"600519": _pos()}, nav_total=100000.0,
        dry_run=True, mode="live", now=datetime.now().isoformat(),
        from_plan=True, buy_block_reason="回撤熔断 21%")
    by_action = {d["action"]: d for d in res["decisions"]}
    assert by_action["sell"]["status"] == "试运行通过（未下单）", by_action
    assert "只停买入" in by_action["buy"]["status"]


# ---------------- 引擎规则执行层 ----------------

def _seed_position(bridge, volume=100):
    o = bridge.broker.submit_order(Order(
        symbol="600519", direction=1, volume=volume,
        order_type=OrderType.LIMIT, limit_price=10.0))
    assert o.status.value == "filled"
    bridge.broker.unfreeze_t1(datetime.now() + timedelta(days=7))


def test_engine_sell_exempt_from_halt_and_buy_budget(tmp_path):
    bridge = _bridge(tmp_path)
    _seed_position(bridge)
    runner = EngineRunner(bridge, cfg={"rules": []}, dry_run=True)
    q = {"price": 10.0, "prev_close": 10.0, "high": 10.5,
         "low": 9.5, "volume": 10000}
    now = datetime.now()
    day = now.date().isoformat()
    sell = Intent("r", "600519", "sell", "清仓", 10.0, all_out=True)
    buy = Intent("r", "600519", "buy", "加仓", 10.0)

    # 熔断 + 预算耗尽：买入被拒，卖出仍通过
    r_sell = runner._execute({"id": "r", "action": {"all": True}}, sell, q,
                             now, day, {"orders": 6, "turnover": 60000.0},
                             cooldown=0, min_ticket=0.0, max_orders=6,
                             max_turnover=60000.0,
                             prices={"600519": 10.0},
                             halted_reason="账户熔断：回撤 21%")
    assert r_sell.get("ok") is True, r_sell
    r_buy = runner._execute({"id": "r", "action": {"value": 10000}}, buy, q,
                            now, day, {"orders": 6, "turnover": 60000.0},
                            cooldown=0, min_ticket=0.0, max_orders=6,
                            max_turnover=60000.0,
                            prices={"600519": 10.0},
                            halted_reason="账户熔断：回撤 21%")
    assert r_buy.get("ok") is False and "仅允许卖出" in r_buy.get("why", "")

    # 预算耗尽但无熔断：卖出仍通过，买入被买入预算拒
    r_sell2 = runner._execute({"id": "r", "action": {"all": True}}, sell, q,
                              now, day, {"orders": 6, "turnover": 60000.0},
                              cooldown=0, min_ticket=0.0, max_orders=6,
                              max_turnover=60000.0,
                              prices={"600519": 10.0})
    assert r_sell2.get("ok") is True, r_sell2
    r_buy2 = runner._execute({"id": "r", "action": {"value": 10000}}, buy, q,
                             now, day, {"orders": 6, "turnover": 60000.0},
                             cooldown=0, min_ticket=0.0, max_orders=6,
                             max_turnover=60000.0,
                             prices={"600519": 10.0})
    assert r_buy2.get("ok") is False and "买入" in r_buy2.get("why", "")


def test_engine_large_sell_slices_into_queue(tmp_path):
    bridge = _bridge(tmp_path)
    _seed_position(bridge, volume=2000)
    runner = EngineRunner(bridge, cfg={"rules": [], "executor": "rqalpha",
                                      "enabled": True}, dry_run=False)
    sell = Intent("r", "600519", "sell", "清仓", 12.9, all_out=True)
    now = datetime(2026, 12, 7, 9, 30)
    out = runner._execute(
        {"id": "r", "action": {"all": True}}, sell,
        {"price": 12.9, "prev_close": 12.9, "high": 13.0, "low": 12.8,
         "volume": 10000}, now, "2026-12-07",
        {"orders": 0, "turnover": 0.0}, cooldown=0, min_ticket=0.0,
        max_orders=6, max_turnover=60000.0, prices={"600519": 12.9})
    assert out.get("queued") and len(out.get("sell_slices") or []) == 2, out
    due = pending(bridge.broker.db_path, now="2026-12-07T09:31:00")
    assert len(due) == 1
    later = pending(bridge.broker.db_path, now="2026-12-07T09:36:00")
    assert len(later) == 2


# ---------------- 条件单执行层 ----------------

def _cond(bridge, side, value=0, volume=0):
    orders = ConditionalOrders(bridge.account_db_path)
    exp = (datetime.now() + timedelta(days=2)).isoformat(timespec="minutes")
    ok, msg, oid = orders.create({
        "symbol": "600519", "side": side, "cond_type": "price_below",
        "cond_value": 10.5, "value": value, "volume": volume,
        "expiry": exp}, min_ticket=0)
    assert ok, msg
    return orders, oid


def test_condition_sell_exempt_from_buy_budget(tmp_path):
    bridge = _bridge(tmp_path)
    _seed_position(bridge)
    orders, sid = _cond(bridge, "sell", volume=100)
    _, bid = _cond(bridge, "buy", value=5000)
    state = EngineState(bridge.account_db_path)
    day = datetime.now().date().isoformat()
    state.bump_budget(day, 1, 0.0)            # 买入预算已用尽
    runner = ConditionRunner(bridge, orders, dry_run=True, max_per_day=1,
                             min_ticket_cny=0, state=state, executor="legacy")
    out = runner.tick(quotes={"600519": {"price": 10.0, "prev_close": 10.0,
                                        "change_pct": -1.0}})
    assert any(x["id"] == sid for x in out["filled"]), out
    assert any(x["id"] == bid for x in out["rejected"]), out


def test_condition_buy_held_on_account_halt_but_sell_runs(tmp_path, monkeypatch):
    import paper_trading.engine.runner as runner_mod

    bridge = _bridge(tmp_path)
    _seed_position(bridge)
    orders, sid = _cond(bridge, "sell", volume=100)
    _, bid = _cond(bridge, "buy", value=5000)
    monkeypatch.setattr(
        runner_mod, "account_guard",
        lambda *a, **k: {"nav": bridge.broker.get_nav({"600519": 10.0}),
                         "halted": True, "drawdown": 0.21,
                         "daily_loss": 0.0, "why": "组合回撤 21%"})
    state = EngineState(bridge.account_db_path)
    runner = ConditionRunner(bridge, orders, dry_run=True, max_per_day=8,
                             min_ticket_cny=0, state=state, executor="legacy")
    out = runner.tick(quotes={"600519": {"price": 10.0, "prev_close": 10.0,
                                        "change_pct": -1.0}})
    assert any(x["id"] == sid for x in out["filled"]), out
    assert any(x["id"] == bid for x in out["held"]), out
