"""AI 交易员单测（fake LLM + 禁网，离线可跑，覆盖钳制/幂等/坏输出）。"""
import json
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from paper_trading.agent import AgentConfig, AgentTrader  # noqa: E402
from paper_trading.llm.provider import LLMConfig  # noqa: E402
from paper_trading.models import Bar, Order, OrderType, Position  # noqa: E402


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """禁网铁律：单测永不碰真实行情源（有网环境会拉回真数据污染断言）。"""
    from paper_trading.cli import TradingBridge

    monkeypatch.setattr(
        TradingBridge, "sync_data",
        lambda self, symbols: {"ok": True, "symbols": symbols, "updated": {}})


@pytest.fixture(autouse=True)
def _sched_due(monkeypatch):
    """定时闸固定在 17:00（默认 16:45 时段已到），历史用例不受真实时钟影响。"""
    from paper_trading.agent import schedule as sch

    monkeypatch.setattr(sch, "_now", lambda: datetime(2026, 9, 29, 17, 0))


def mkbar(sym, day, close):
    return Bar(symbol=sym, timestamp=datetime(2024, 1, 1) + timedelta(days=day),
               open=close, high=close + 1, low=close - 1, close=close, volume=100)


def _bridge(tmp, bars):
    import paper_trading.cli as hb

    f1 = tempfile.mktemp(suffix=".db", dir=tmp)
    f2 = tempfile.mktemp(suffix=".db", dir=tmp)
    cfg = Path(tmp) / "legacy-engine.yaml"
    cfg.write_text("engine:\n  executor: legacy\n  backtest_engine: legacy\n",
                   encoding="utf-8")
    b = hb.TradingBridge(data_db=f1, account_db=f2, config_path=str(cfg),
                        secrets_path=str(Path(tmp) / "s.json"))
    b.data_db.upsert_bars(bars)
    b.llm_save("custom", "https://x/v1", "m", "k")  # fake 源，chat 由单测替换
    return b


def _fresh_bars(n=30, base=10.0):
    return [mkbar("600519", 10_000 + i, base + i * 0.1) for i in range(n)]
    # day 10000+ → 日期远超今天，保证“新鲜”守卫通过


def test_agent_buy_fills_and_logs(monkeypatch, tmp_path):
    from paper_trading.llm import provider as prov

    plan = {"actions": [{"action": "buy", "symbol": "600519",
                         "volume": 100, "price": None, "reason": "测试"}],
            "summary": "买一手试试"}
    monkeypatch.setattr(prov, "chat", lambda cfg, m, system="": json.dumps(plan))
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(max_orders_per_run=3, max_order_value=20000.0))
    res = t.run(["600519"])
    assert res["ok"] and len(res["decisions"]) == 1
    assert res["decisions"][0]["status"].startswith("已成交")
    assert b.broker.get_position("600519").total_volume == 100
    ops = b.broker.get_op_log(5)
    assert ops[0]["action"] == "ai:decide" and ops[0]["ok"] == 1


def test_portfolio_context_exposed(tmp_path):
    """组合级约束进上下文；母库缺 sector 时如实标 unavailable。"""
    from paper_trading.agent.loop import _basis_known

    b = _bridge(str(tmp_path), _fresh_bars())
    ctx = b.llm_context(max_ops=2, max_nav=2, closes_n=3, symbols=[])
    p = ctx["portfolio"]
    assert p["cash_pct"] is not None and p["exposure_pct"] is not None
    assert p["positions_count"] == 0
    assert p["sector_source"] == "unavailable"
    assert _basis_known("portfolio.exposure_pct")   # portfolio 是合法 basis 前缀


def test_require_stop_rejects_buy_without_stop(monkeypatch, tmp_path):
    """require_stop=true：买入缺 risk_stop/卖出条件 → 拒单。"""
    from paper_trading.llm import provider as prov

    plan = {"actions": [{"action": "buy", "symbol": "600519", "volume": 100,
                         "price": None, "reason": "低估",
                         "basis": ["recent_closes"]}], "summary": "买"}
    monkeypatch.setattr(prov, "chat", lambda cfg, m, system="": json.dumps(plan))
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(max_orders_per_run=3, max_order_value=20000.0,
                                   require_stop=True))
    res = t.run(["600519"])
    assert "止损安排" in res["decisions"][0]["status"]
    assert b.broker.get_position("600519") is None


def test_require_stop_accepts_with_risk_stop(monkeypatch, tmp_path):
    from paper_trading.llm import provider as prov

    plan = {"actions": [{"action": "buy", "symbol": "600519", "volume": 100,
                         "price": None, "reason": "低估", "risk_stop": 1450.0,
                         "basis": ["recent_closes"]}], "summary": "买"}
    monkeypatch.setattr(prov, "chat", lambda cfg, m, system="": json.dumps(plan))
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(max_orders_per_run=3, max_order_value=20000.0,
                                   require_stop=True))
    res = t.run(["600519"])
    assert res["decisions"][0]["status"].startswith("已成交")


def test_price_deviation_gate_rejects_scale_pollution(monkeypatch, tmp_path):
    """2026-10-27 事故重演：执行价 175.96（母库后复权）vs 计划基准价 22.25 → 拒单。

    事故中三道闸全过（涨跌停带/单笔上限都以污染价自洽），只有跨时点的
    计划基准价能把尺度错误拦下来。阈值默认 30%（A股最大日波幅）。
    """
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(max_orders_per_run=3, max_order_value=20000.0))
    day = datetime.now().date().isoformat()
    bars = {"600519": b.data_db.get_bars("600519", limit=30)}
    last_close = round(float(bars["600519"][-1].close), 2)
    # 计划是干净口径（price_source=last_close 是计划生成时的定稿收盘）
    b.broker.save_plan(day, ["600519"], {
        "actions": [{"action": "buy", "symbol": "600519", "volume": 100,
                     "price": last_close, "price_source": "last_close",
                     "reason": "低估", "basis": ["recent_closes"]}],
        "summary": "计划买"})
    pend = b.broker.get_pending_plan(day)
    # 执行时 price_map 被污染成后复权价（约 7.9 倍）
    latest = {s: px * 7.913 for s, px in b.price_map(["600519"]).items()}
    r = t._execute_plan(pend, bars, latest)
    assert r["ok"] and r.get("from_plan") is True
    st = r["decisions"][0]["status"]
    assert "偏离基准价" in st and "拒" in st
    assert b.broker.get_position("600519") is None


def test_price_deviation_gate_allows_normal_move(monkeypatch, tmp_path):
    """正常波动（含 10% 涨跌停内跳空）不触发尺度门禁。"""
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(max_orders_per_run=3, max_order_value=20000.0))
    day = datetime.now().date().isoformat()
    bars = {"600519": b.data_db.get_bars("600519", limit=30)}
    last_close = round(float(bars["600519"][-1].close), 2)
    b.broker.save_plan(day, ["600519"], {
        "actions": [{"action": "buy", "symbol": "600519", "volume": 100,
                     "price": last_close, "price_source": "last_close",
                     "reason": "低估", "basis": ["recent_closes"]}],
        "summary": "计划买"})
    pend = b.broker.get_pending_plan(day)
    latest = {s: px * 1.09 for s, px in b.price_map(["600519"]).items()}  # +9% 跳空
    r = t._execute_plan(pend, bars, latest)
    st = r["decisions"][0]["status"]
    assert "偏离基准价" not in st
    assert b.broker.get_position("600519") is not None


def test_has_sell_condition_helper():
    """止损门禁：卖出条件只对已持仓标的有效（非持仓卖出条件会被解析层拒）。"""
    from paper_trading.agent.loop import _has_sell_condition

    assert _has_sell_condition([{"symbol": "600519", "side": "sell"}], "600519")
    assert _has_sell_condition([{"symbol": "600519", "side": "sell"}], "000001") is False
    assert _has_sell_condition([{"symbol": "600519", "side": "buy"}], "600519") is False
    assert _has_sell_condition(None, "600519") is False


def test_agent_decision_persisted_for_replay(monkeypatch, tmp_path):
    """决策落库 agent_decisions，供回放/审计。"""
    from paper_trading.llm import provider as prov

    plan = {"actions": [{"action": "buy", "symbol": "600519", "volume": 100,
                         "price": None, "reason": "低估",
                         "basis": ["recent_closes"], "thesis": "低估"}], "summary": "买"}
    monkeypatch.setattr(prov, "chat", lambda cfg, m, system="": json.dumps(plan))
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(max_orders_per_run=3, max_order_value=20000.0))
    t.run(["600519"])
    day = datetime.now().date().isoformat()
    d = b.broker.get_agent_decision(day)
    assert d and d["actions"][0]["symbol"] == "600519"
    assert d["actions"][0]["basis"] == ["recent_closes"]
    assert d["mode"] == "live" and not d["from_plan"]


def test_replay_decision_compares_rules(monkeypatch, tmp_path):
    """回放：AI 决策 vs 规则信号对照，不重新下单。"""
    import paper_trading.cli as hb
    from paper_trading.llm import provider as prov

    plan = {"actions": [{"action": "buy", "symbol": "600519", "volume": 100,
                         "price": None, "reason": "低估",
                         "basis": ["recent_closes"]}], "summary": "买"}
    monkeypatch.setattr(prov, "chat", lambda cfg, m, system="": json.dumps(plan))
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(max_orders_per_run=3, max_order_value=20000.0))
    t.run(["600519"])
    day = datetime.now().date().isoformat()
    res = hb._replay_decision(b, day)
    assert res["ok"] and res["date"] == day
    assert len(res["comparison"]) == 1
    assert res["comparison"][0]["symbol"] == "600519"
    assert res["agreement"].endswith("/1")


def test_replay_flags_caliber_mismatch(monkeypatch, tmp_path):
    """R1.5 回放口径检查：决策价 vs 回放价偏离 >30% → 显式告警。"""
    import paper_trading.cli as hb
    from paper_trading.llm import provider as prov

    # LLM 说 buy，落库决策价写成 7.9 倍（模拟事故时点的污染价）
    plan = {"actions": [{"action": "buy", "symbol": "600519", "volume": 100,
                         "price": None, "reason": "低估",
                         "basis": ["recent_closes"]}], "summary": "买"}
    monkeypatch.setattr(prov, "chat", lambda cfg, m, system="": json.dumps(plan))
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(max_orders_per_run=3, max_order_value=1e9))
    t.run(["600519"])
    # 篡改已落库的决策价为污染价
    day = datetime.now().date().isoformat()
    import sqlite3
    c = sqlite3.connect(b.account_db_path)
    row = c.execute("SELECT id, actions_json FROM agent_decisions WHERE decision_date=?",
                    (day,)).fetchone()
    acts = json.loads(row[1])
    acts[0]["price"] = acts[0].get("price") or 12.9
    acts[0]["price"] = acts[0]["price"] * 7.9
    c.execute("UPDATE agent_decisions SET actions_json=? WHERE id=?",
              (json.dumps(acts), row[0]))
    c.commit()
    c.close()

    res = hb._replay_decision(b, day)
    assert res["ok"] and res["caliber_warnings"], "污染决策价应触发口径告警"
    assert "偏离" in res["caliber_warnings"][0]
    # 正常决策（价格未篡改）不告警
    b.broker.save_agent_decision(decision_date=day + "x",
                                 actions=[{"action": "hold", "symbol": "600519",
                                           "price": 12.9}])
    res2 = hb._replay_decision(b, day + "x")
    assert res2["ok"] and not res2["caliber_warnings"]


def test_save_agent_decision_roundtrip(tmp_path):
    b = _bridge(str(tmp_path), _fresh_bars())
    did = b.broker.save_agent_decision(
        decision_date="2026-10-27", plan_id=3, mode="live", from_plan=True,
        pool_source="screening", summary="测试",
        actions=[{"action": "buy", "symbol": "600519", "basis": ["recent_closes"]}],
        conditions={"created": []}, result={"decisions": []})
    assert did > 0
    d = b.broker.get_agent_decision("2026-10-27", plan_id=3)
    assert d["plan_id"] == 3 and d["actions"][0]["basis"] == ["recent_closes"]
    assert b.broker.get_agent_decision("2026-01-01") is None


def test_agent_basis_and_audit_fields_recorded(monkeypatch, tmp_path):
    """决策可审计：basis/论点/止损/置信度/持有期被记录进流水。"""
    from paper_trading.llm import provider as prov

    plan = {"actions": [{"action": "buy", "symbol": "600519", "volume": 100,
                         "price": None, "reason": "低估",
                         "basis": ["recent_closes", "financial_summary.roe_5y_avg"],
                         "thesis": "估值低于历史中枢", "catalyst": "业绩改善",
                         "risk_stop": 1450.0, "confidence": 72,
                         "expected_hold_days": 20, "position_size_reason": "小仓位"}],
            "summary": "买"}
    monkeypatch.setattr(prov, "chat", lambda cfg, m, system="": json.dumps(plan))
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(max_orders_per_run=3, max_order_value=20000.0))
    res = t.run(["600519"])
    d = res["decisions"][0]
    assert d["status"].startswith("已成交")
    assert d["basis"] == ["recent_closes", "financial_summary.roe_5y_avg"]
    assert d["risk_stop"] == 1450.0 and d["confidence"] == 72
    assert d["expected_hold_days"] == 20 and d["thesis"] == "估值低于历史中枢"
    ops = [o for o in b.broker.get_op_log(5) if o["action"] == "ai:decide"]
    assert "basis" in (ops[0]["result"] or "")


def test_agent_require_basis_rejects_missing(monkeypatch, tmp_path):
    """require_basis=True：buy/sell 缺 basis 直接拒单（数据判断不可绕过）。"""
    from paper_trading.llm import provider as prov

    plan = {"actions": [{"action": "buy", "symbol": "600519", "volume": 100,
                         "price": None, "reason": "感觉会涨"}], "summary": "买"}
    monkeypatch.setattr(prov, "chat", lambda cfg, m, system="": json.dumps(plan))
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(max_orders_per_run=3, max_order_value=20000.0,
                                   require_basis=True))
    res = t.run(["600519"])
    d = res["decisions"][0]
    assert "basis" in d["status"]
    assert b.broker.get_position("600519") is None


def test_agent_basis_unknown_field_rejected(monkeypatch, tmp_path):
    """basis 引用不存在的字段 → 拒绝（防编造数据）。"""
    from paper_trading.llm import provider as prov

    plan = {"actions": [{"action": "buy", "symbol": "600519", "volume": 100,
                         "price": None, "reason": "编造",
                         "basis": ["不存在的字段"]}], "summary": "买"}
    monkeypatch.setattr(prov, "chat", lambda cfg, m, system="": json.dumps(plan))
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(max_orders_per_run=3, max_order_value=20000.0))
    res = t.run(["600519"])
    assert "未知数据字段" in res["decisions"][0]["status"]


def test_agent_basis_bad_type_rejected(monkeypatch, tmp_path):
    """basis 类型非法 → 拒绝（fail-closed）。"""
    from paper_trading.llm import provider as prov

    plan = {"actions": [{"action": "buy", "symbol": "600519", "volume": 100,
                         "price": None, "reason": "坏类型", "basis": 123}],
            "summary": "买"}
    monkeypatch.setattr(prov, "chat", lambda cfg, m, system="": json.dumps(plan))
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(max_orders_per_run=3, max_order_value=20000.0))
    res = t.run(["600519"])
    assert "basis" in res["decisions"][0]["status"]


def test_agent_rejects_bad_actions(monkeypatch, tmp_path):
    from paper_trading.llm import provider as prov

    plan = {"actions": [
        {"action": "buy", "symbol": "999999", "volume": 100, "reason": "池外"},
        {"action": "buy", "symbol": "600519", "volume": 50, "reason": "零股"},
        {"action": "dance", "symbol": "600519", "volume": 100, "reason": "乱动"},
    ], "summary": "全拒"}
    monkeypatch.setattr(prov, "chat", lambda cfg, m, system="": json.dumps(plan))
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig())
    res = t.run(["600519"])
    assert res["ok"]
    assert all("拒绝" in d["status"] for d in res["decisions"])
    assert b.broker.get_order_history(10) == [] or all(
        o["status"] == "rejected" for o in b.broker.get_order_history(10))


def test_agent_sells_holding_outside_pool(monkeypatch, tmp_path):
    """持仓退出筛选池后仍能卖：卖出白名单来自真实持仓，不是本轮池。"""
    from paper_trading.llm import provider as prov

    bars = _fresh_bars() + [mkbar("000001", 10_000 + i, 10.0) for i in range(30)]
    b = _bridge(str(tmp_path), bars)
    b.broker.submit_order(Order(
        symbol="600519", direction=1, volume=100, order_type=OrderType.LIMIT,
        limit_price=12.9, prev_close=12.9, ref_high=13.5, ref_low=12.5))
    b.broker.unfreeze_t1(datetime.now() + timedelta(days=10))
    assert b.broker.get_position("600519").available_volume == 100
    plan = {"actions": [{"action": "sell", "symbol": "600519", "volume": 100,
                         "reason": "池外持仓离场"}], "summary": "卖池外持仓"}
    monkeypatch.setattr(prov, "chat", lambda cfg, m, system="": json.dumps(plan))
    res = AgentTrader(b, AgentConfig(picks_enabled=False)).run(["000001"])
    assert res["ok"]
    assert res["decisions"][0]["status"].startswith("已成交")
    assert b.broker.get_position("600519") is None


def test_agent_arms_ai_conditions(monkeypatch, tmp_path):
    """决策 JSON 里的 conditions 现在挂到条件单仓库，由引擎盘中触发。"""
    from paper_trading.engine.conditional import ConditionalOrders
    from paper_trading.llm import provider as prov

    exp = (datetime.now() + timedelta(days=2)).date().isoformat()
    plan = {"actions": [], "conditions": [{
        "symbol": "600519", "side": "buy",
        "cond": {"type": "price_below", "value": 10.5},
        "value": 8000, "expiry": exp, "reason": "回踩支撑"}],
        "summary": "挂条件"}
    monkeypatch.setattr(prov, "chat", lambda cfg, m, system="": json.dumps(plan))
    b = _bridge(str(tmp_path), _fresh_bars())
    res = AgentTrader(b, AgentConfig(picks_enabled=False)).run(["600519"])
    assert res["ok"] and res["conditions"]["n_created"] == 1
    o = ConditionalOrders(b.account_db_path).list_all(5)[0]
    assert o["status"] == "armed" and o["source"] == "ai"
    assert o["cond_type"] == "price_below" and o["cond_value"] == 10.5


def test_condition_scale_gate_rejects_polluted_value():
    """条件尺度闸（2026-10-27 事故）：000792 现价 22.24 挂 180 止盈 → 拒。"""
    from paper_trading.engine.ai_conditions import parse_conditions_verbose

    exp = (datetime.now() + timedelta(days=2)).date().isoformat()
    raw = json.dumps({"conditions": [
        {"symbol": "000792", "side": "sell",
         "cond": {"type": "price_above", "value": 180.0},
         "volume": 100, "expiry": exp, "reason": "止盈"},
        {"symbol": "000792", "side": "sell",
         "cond": {"type": "price_below", "value": 20.0},
         "volume": 100, "expiry": exp, "reason": "止损"},
    ]})
    valid, rejected = parse_conditions_verbose(
        raw, ["000792"], holdings=["000792"],
        prices={"000792": 22.24})
    assert len(valid) == 1 and valid[0]["cond_value"] == 20.0   # 0.90× 放行
    assert len(rejected) == 1
    assert "偏离现价" in rejected[0]["why"]                       # 8.1× 拒掉
    # pct_* 是百分比类型，不适用尺度闸
    raw2 = json.dumps({"conditions": [
        {"symbol": "000792", "side": "buy",
         "cond": {"type": "pct_below", "value": 3.0},
         "value": 8000, "expiry": exp}]})
    v2, r2 = parse_conditions_verbose(raw2, ["000792"],
                                      prices={"000792": 22.24})
    assert len(v2) == 1 and not r2


def test_ai_condition_fills_through_engine(monkeypatch, tmp_path):
    """端到端：AI 挂条件 → ConditionRunner 盘中触发 → 成交（不是二次下单）。"""
    from paper_trading.engine.conditional import ConditionalOrders
    from paper_trading.engine.runner import ConditionRunner
    from paper_trading.llm import provider as prov

    exp = (datetime.now() + timedelta(days=2)).date().isoformat()
    plan = {"actions": [], "conditions": [{
        "symbol": "600519", "side": "buy",
        "cond": {"type": "price_below", "value": 10.5},
        "value": 8000, "expiry": exp, "reason": "回踩买入"}],
        "summary": "条件单"}
    monkeypatch.setattr(prov, "chat", lambda cfg, m, system="": json.dumps(plan))
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(picks_enabled=False))
    assert t.run(["600519"])["conditions"]["n_created"] == 1
    quotes = {"600519": {"code": "600519", "price": 10.4, "prev_close": 10.5,
                         "high": 10.6, "low": 10.3, "volume": 1e6,
                         "change_pct": -1.0}}
    r = ConditionRunner(b, ConditionalOrders(b.account_db_path),
                        min_ticket_cny=0).tick(quotes)
    assert r["filled"], r
    assert b.broker.get_position("600519").total_volume > 0


def test_agent_plan_conditions_arm_on_execute(monkeypatch, tmp_path):
    """计划阶段只保存条件；到目标交易日执行计划时才挂单。"""
    from paper_trading.engine.conditional import ConditionalOrders
    from paper_trading.llm import provider as prov

    exp = (datetime.now() + timedelta(days=3)).date().isoformat()
    plan = {"actions": [], "conditions": [{
        "symbol": "600519", "side": "buy",
        "cond": {"type": "price_above", "value": 13.5},
        "value": 8000, "expiry": exp, "reason": "突破"}],
        "summary": "计划条件"}
    monkeypatch.setattr(prov, "chat", lambda cfg, m, system="": json.dumps(plan))
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(picks_enabled=False))
    r = t.run(["600519"], plan_only=True)
    co = ConditionalOrders(b.account_db_path)
    assert co.list_all(5) == []          # 计划不提前挂单
    pend = b.broker.get_pending_plan(r["plan_date"])
    assert pend["plan"]["conditions"]
    res = t._execute_plan(pend, {"600519": b.data_db.get_bars("600519", limit=30)},
                          b.price_map(["600519"]))
    assert res["conditions"]["n_created"] == 1
    assert co.list_all(5)[0]["status"] == "armed"


def test_plan_condition_expiry_bumped_to_execution_day(monkeypatch, tmp_path):
    """跨周计划：条件 expiry 落在执行日前（如周六）→ 顺延到执行日并留痕。

    日期全部相对今天构造，避免“运行日恰好在执行日”时不再触发顺延
    （exp == exec_day 是合法的“覆盖到当天”，不该顺延——测试别赌运行日）。
    """
    from paper_trading.engine.conditional import ConditionalOrders
    from paper_trading.llm import provider as prov

    today = datetime.now().date()
    exp = (today + timedelta(days=1)).isoformat()
    exec_day = (today + timedelta(days=3)).isoformat()
    plan = {"actions": [], "conditions": [{
        "symbol": "600519", "side": "buy",
        "cond": {"type": "price_below", "value": 10.5},
        "value": 8000, "expiry": exp, "reason": "回踩"}],
        "summary": "跨周计划"}
    monkeypatch.setattr(prov, "chat", lambda cfg, m, system="": json.dumps(plan))
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(picks_enabled=False))
    r = t.run(["600519"], plan_only=True)
    pend = b.broker.get_pending_plan(r["plan_date"])
    assert pend["plan"]["conditions"][0]["expiry"] == exp  # 存档保留原始值
    res = t._execute_plan(pend, {"600519": b.data_db.get_bars("600519", limit=30)},
                          b.price_map(["600519"]), exec_day=exec_day)
    assert res["conditions"]["n_created"] == 1
    o = ConditionalOrders(b.account_db_path).list_all(5)[0]
    assert o["expiry"].startswith(exec_day)         # 顺延到执行日
    assert "顺延" in (o["note"] or "")                # 调整留痕可审计


def test_close_nav_snapshot_once_per_day(tmp_path):
    """收盘计划窗口记一条收盘 NAV（nav:close 幂等），避免 NAV 序列空洞。"""
    import json as _json

    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(picks_enabled=False))
    t._snapshot_close_nav(["600519"], "2026-10-23")
    t._snapshot_close_nav(["600519"], "2026-10-23")     # 同日重复调用不重复记
    navs = b.get_nav_history()
    assert len(navs) == 1
    ops = [o for o in b.broker.get_op_log(10) if o["action"] == "nav:close"]
    assert len(ops) == 1
    assert _json.loads(ops[0]["params"])["symbols"] == 1


def test_nav_close_idempotent_for_explicit_past_day(tmp_path):
    """幂等按业务日判断：day 不等于今天时也不能重复记（Issue #2 回归）。

    写入时间戳永远是 today，只有 result.date 记住业务日；只按 timestamp
    匹配会让补记历史日/次日重跑永远查不到，从而重复插 nav_history。
    """
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(picks_enabled=False))
    t._snapshot_close_nav(["600519"], "2020-01-02")
    t._snapshot_close_nav(["600519"], "2020-01-02")
    assert b.broker.has_operation("nav:close", "2020-01-02")
    assert not b.broker.has_operation("nav:close", "2020-01-03")
    assert len(b.get_nav_history()) == 1


def _held_bridge(monkeypatch, tmp_path):
    """买出 100 股持仓的 bridge（D3 用例共用）。"""
    from paper_trading.llm import provider as prov

    plan = {"actions": [{"action": "buy", "symbol": "600519",
                         "volume": 100, "price": None, "reason": "t"}],
            "summary": "持仓后测 raw 闸"}
    monkeypatch.setattr(prov, "chat", lambda cfg, m, system="": json.dumps(plan))
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(max_orders_per_run=3, max_order_value=20000.0))
    t.run(["600519"])
    assert b.broker.get_position("600519").total_volume == 100
    return b, t


def test_close_nav_skips_when_today_raw_missing(monkeypatch, tmp_path):
    """D3（2026-11-16）：当日 raw 未入库 ⇒ 整笔跳过。

    旧实现拿 bar_source "最新一根"（不限日期）——11-16 计划窗口给 5/6 持仓
    用了上一交易日价（NAV 高估 2,120 元）。收盘 NAV 只认当日 raw 定稿价。
    """
    b, t = _held_bridge(monkeypatch, tmp_path)
    today = datetime.now().date().isoformat()
    t._snapshot_close_nav(["600519"], today)
    assert len(b.get_nav_history()) == 0     # 等 20:50 nav-close 用定稿价补写


def test_close_nav_writes_with_today_raw(monkeypatch, tmp_path):
    """D3 正向：当日 raw 在库 ⇒ 写入，且值=现金+持仓×当日 raw 收盘。"""
    b, t = _held_bridge(monkeypatch, tmp_path)
    today = datetime.now().date().isoformat()
    ts = datetime.now().replace(hour=15, minute=0, second=0, microsecond=0)
    b.data_db.upsert_raw_bars([Bar(symbol="600519", timestamp=ts,
                                   open=12.0, high=12.5, low=11.5,
                                   close=12.0, volume=1000)])
    t._snapshot_close_nav(["600519"], today)
    navs = b.get_nav_history()
    assert len(navs) == 1
    cash = b.broker.get_cash()
    assert abs(float(navs[-1]["total_value"]) - (cash + 100 * 12.0)) < 0.01


def test_plan_exists_still_snapshots_close_nav(tmp_path):
    """计划已存在（其他入口写入/上次快照失败）时仍要补记当日 NAV。"""
    from paper_trading.utils.trading_calendar import next_trading_day

    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(picks_enabled=False))
    plan_date = next_trading_day(datetime.now()).isoformat()
    b.broker.save_plan(plan_date, ["600519"], {"actions": [], "summary": ""})
    today = datetime.now().date().isoformat()

    r = t._plan(["600519"], require_today=True)
    assert r["skipped"] == "plan-exists"
    assert b.broker.has_operation("nav:close", today)
    assert len(b.get_nav_history()) == 1

    t._plan(["600519"], require_today=True)             # 下一个 tick 不重复记
    assert len(b.get_nav_history()) == 1


def test_arm_rejects_sell_condition_without_holding(tmp_path):
    """挂单层兜底：给非持仓挂卖出条件必须拒（计划 #12 暴露的口子）。

    计划是过夜保存的：解析时点的持仓可能到执行时点已变化，所以
    `_arm_conditions` 是最后一道闸——宁可拒掉也绝不挂必然失败的卖单。
    """
    from paper_trading.engine.conditional import ConditionalOrders

    exp = (datetime.now() + timedelta(days=2)).date().isoformat()
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(picks_enabled=False))
    conds = [{"symbol": "600519", "side": "sell", "cond_type": "price_below",
              "cond_value": 10.0, "volume": 100, "value": 0,
              "expiry": f"{exp}T23:59", "note": "非持仓卖出", "source": "ai"}]
    res = t._arm_conditions(conds)
    assert res["n_created"] == 0 and res["n_rejected"] == 1
    assert "持仓" in res["rejected"][0]["why"]
    assert ConditionalOrders(b.account_db_path).list_all(5) == []


def test_arm_rejects_buy_condition_conflicting_with_sell_action(tmp_path):
    """计划自相矛盾必须拒绝（2026-11-23 计划 #28 事故）。

    同一批动作里有 `sell 000426`，条件里却挂 `price_below 18.5 buy 000426`；
    当日卖单被单轮上限丢掉后买单照常成交，方向和计划相反。
    """
    from paper_trading.engine.conditional import ConditionalOrders

    exp = (datetime.now() + timedelta(days=2)).date().isoformat()
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(picks_enabled=False))
    conds = [{"symbol": "600519", "side": "buy", "cond_type": "price_below",
              "cond_value": 10.0, "volume": 100, "value": 0,
              "expiry": f"{exp}T23:59", "note": "逢低买", "source": "ai"}]
    res = t._arm_conditions(
        conds, actions=[{"action": "sell", "symbol": "600519", "volume": 100}])
    assert res["n_created"] == 0 and res["n_rejected"] == 1
    assert "离场优先" in res["rejected"][0]["why"]
    assert ConditionalOrders(b.account_db_path).list_all(5) == []


def test_arm_mother_rejects_buy_condition_on_non_buy_signal(tmp_path):
    """2026-12-13 母侧审计：买入条件曾绕过 `_mother_block`，HOLD/AVOID 也能挂。"""
    from types import SimpleNamespace

    b = _bridge(str(tmp_path), _fresh_bars())
    b.scheme = SimpleNamespace(source="mother")
    t = AgentTrader(b, AgentConfig(picks_enabled=False))
    today = datetime.now().date().isoformat()
    t._mother_refs = lambda: ({"600519": {
        "signal": "HOLD", "buy_zone": "8-12", "ai_failed": False}}, today)
    exp = (datetime.now() + timedelta(days=2)).date().isoformat()
    res = t._arm_conditions([{
        "symbol": "600519", "side": "buy", "cond_type": "price_below",
        "cond_value": 11.0, "value": 8000, "expiry": exp,
        "note": "回踩", "source": "ai"}])
    assert res["n_created"] == 0 and res["n_rejected"] == 1
    assert "母策略" in res["rejected"][0]["why"] and "HOLD" in res["rejected"][0]["why"]


def test_arm_mother_allows_valid_buy_condition(tmp_path):
    from types import SimpleNamespace

    b = _bridge(str(tmp_path), _fresh_bars())
    b.scheme = SimpleNamespace(source="mother")
    t = AgentTrader(b, AgentConfig(picks_enabled=False))
    today = datetime.now().date().isoformat()
    t._mother_refs = lambda: ({"600519": {
        "signal": "BUY", "buy_zone": "10-12", "ai_failed": False}}, today)
    exp = (datetime.now() + timedelta(days=2)).date().isoformat()
    res = t._arm_conditions([{
        "symbol": "600519", "side": "buy", "cond_type": "price_below",
        "cond_value": 11.0, "value": 8000, "expiry": exp,
        "note": "回踩", "source": "ai"}])
    assert res["n_created"] == 1, res


def test_arm_mother_cancels_stale_buy_condition(tmp_path):
    """母信号转 AVOID 后，已挂买入条件必须撤销（不只补卖）。"""
    from types import SimpleNamespace

    from paper_trading.engine.conditional import ConditionalOrders

    b = _bridge(str(tmp_path), _fresh_bars())
    b.scheme = SimpleNamespace(source="mother")
    t = AgentTrader(b, AgentConfig(picks_enabled=False))
    exp = (datetime.now() + timedelta(days=2)).date().isoformat()
    co = ConditionalOrders(b.account_db_path)
    ok, msg, _ = co.create({
        "symbol": "600519", "side": "buy", "cond_type": "price_below",
        "cond_value": 11.0, "value": 8000, "expiry": exp})
    assert ok, msg
    today = datetime.now().date().isoformat()
    t._mother_refs = lambda: ({"600519": {
        "signal": "AVOID", "buy_zone": "11-12", "ai_failed": False}}, today)
    res = t._arm_conditions([])          # 即使本批没有新条件也要复核已挂条件
    assert res["cancelled"] and res["cancelled"][0]["symbol"] == "600519"
    row = co.list_all(1)[0]
    assert row["status"] == "cancelled"
    assert "母策略" in (row["detail"] or "")


def test_held_trading_days_refetches_when_window_too_short():
    """30 根日线覆盖不到建仓日时会多数/少数；必须补足，不能把 30 当全部。"""
    from types import SimpleNamespace

    t = AgentTrader.__new__(AgentTrader)
    t.cfg = AgentConfig(min_holding_days=120)
    pos = SimpleNamespace(entry_day="2026-01-05", total_volume=100)
    long_bars = [SimpleNamespace(timestamp=datetime(2026, 1, 5) + timedelta(days=i))
                 for i in range(150)]
    t.bridge = SimpleNamespace(
        broker=SimpleNamespace(get_position=lambda sym: pos),
        bar_source=SimpleNamespace(get_bars=lambda sym, limit: long_bars))
    short = long_bars[-30:]
    assert t._held_trading_days("600519", "2026-08-01", short) == 150
    # 补取后仍覆盖不到建仓日：放弃闸门（数据缺口不锁仓）
    t.bridge.bar_source = SimpleNamespace(get_bars=lambda sym, limit: short)
    assert t._held_trading_days("600519", "2026-08-01", short) is None


def test_arm_clamps_buy_condition_to_order_cap(monkeypatch, tmp_path):
    """买入条件的 value 超单笔上限时按上限截断（G2-6 同一把尺子）。

    夜间复核发现 179–182/186 挂 15k/20k，超 NAV10% ≈9.3k，触发必被风控拒。
    """
    import json as _json

    from paper_trading.engine.conditional import ConditionalOrders

    exp = (datetime.now() + timedelta(days=2)).date().isoformat()
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(picks_enabled=False))
    monkeypatch.setattr(AgentTrader, "_prompt_order_cap",
                        lambda self, syms: 9000.0)
    res = t._arm_conditions([{
        "symbol": "600519", "side": "buy", "cond_type": "price_below",
        "cond_value": 10.0, "volume": 0, "value": 20000.0,
        "expiry": f"{exp}T23:59", "note": "回踩", "source": "ai"}])
    assert res["n_created"] == 1, res
    row = ConditionalOrders(b.account_db_path).list_all(5)[0]
    assert row["value"] == 9000.0
    assert _json.loads(row["detail"])["raw"]["value_original"] == 20000.0

    # 显式 volume 超限：直接拒，不擅自改股数
    res2 = t._arm_conditions([{
        "symbol": "000001", "side": "buy", "cond_type": "price_below",
        "cond_value": 10.0, "volume": 1000, "value": 0,
        "expiry": f"{exp}T23:59", "note": "x", "source": "ai"}])
    assert res2["n_created"] == 0 and res2["n_rejected"] == 1
    assert "超单笔上限" in res2["rejected"][0]["why"]


def test_action_style_is_audited(tmp_path):
    """:8080 万能型：AI 声明 style，执行层落审计（不限制选股风格）。"""
    from datetime import datetime

    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(max_orders_per_run=3,
                                   max_order_value=20000.0))
    res = t._execute_actions(
        actions=[{"action": "buy", "symbol": "600519", "volume": 100,
                  "reason": "趋势突破", "basis": ["recent_closes"],
                  "risk_stop": 8.0, "style": "trend"}],
        summary="", symbols=["600519"], all_bars={"600519": _fresh_bars()},
        latest_prices={"600519": 12.9}, cash=1000000.0, positions={},
        nav_total=1000000.0, dry_run=True, mode="live",
        now=datetime.now().isoformat(), from_plan=False)
    assert res["decisions"][0]["style"] == "trend"


def test_trader_prompt_has_exit_playbook():
    """离场三件套（止损/放飞/清仓）必须写进系统提示，且不破坏 JSON 占位符。"""
    from paper_trading.agent.prompts import TRADER_SYSTEM

    system = TRADER_SYSTEM.format(
        max_order_value=20000, max_orders=3, max_conditions=5,
        condition_max_days=3, min_ticket=5000)
    for kw in ("离场纪律", "止损", "放飞", "清仓", "什么情况就卖",
               "卖出条件只能挂在当前持仓", "price_below 卖出条件",
               "price_above 卖出条件"):
        assert kw in system, kw
    assert '"actions"' in system          # JSON 模板完好


def test_agent_garbage_output_safe(monkeypatch, tmp_path):
    from paper_trading.llm import provider as prov

    monkeypatch.setattr(prov, "chat", lambda cfg, m, system="": "今天天气不错！！")
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig())
    res = t.run(["600519"])
    assert res["ok"] and res["decisions"] == []


def test_agent_idempotent_same_day(monkeypatch, tmp_path):
    from paper_trading.llm import provider as prov

    plan = {"actions": [], "summary": "不动"}
    monkeypatch.setattr(prov, "chat", lambda cfg, m, system="": json.dumps(plan))
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig())
    assert t.run(["600519"])["ok"]
    res2 = t.run(["600519"])
    assert res2.get("skipped") == "already-decided"
    # 跳过也记流水（面板可见“今日已决策”）
    assert any("already-decided" in (o["result"] or "")
               for o in b.broker.get_op_log(10) if o["action"] == "ai:decide")


def test_agent_skip_does_not_lock_day(monkeypatch, tmp_path):
    """no-fresh-bars 这类跳过不算实质决策，不锁死当日后来的真跑。"""
    from paper_trading.llm import provider as prov

    plan = {"actions": [], "summary": "不动"}
    monkeypatch.setattr(prov, "chat", lambda cfg, m, system="": json.dumps(plan))
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig())
    assert not t._decided_today()
    b.broker.log_operation("ai:decide", {"symbols": ["600519"]}, True,
                           {"skipped": "no-fresh-bars"}, None, None)
    assert not t._decided_today()  # 跳过不锁
    assert t.run(["600519"])["ok"]  # 真跑仍可执行（fake bars 新鲜）
    assert t._decided_today()  # 实质决策后锁定


def test_agent_llm_timeout_retries_once(monkeypatch, tmp_path):
    """超时重试一次：第一次超时、第二次成功则整体成功。"""
    from paper_trading.agent import loop as agent_loop
    from paper_trading.llm import LLMError, provider as prov

    calls = {"n": 0}

    def flaky(cfg, messages, system=""):
        calls["n"] += 1
        if calls["n"] == 1:
            raise LLMError("请求失败：TimeoutError: timed out")
        return '{"actions": [], "summary": "ok"}'

    monkeypatch.setattr(prov, "chat", flaky)
    cfg = AgentConfig(llm_timeout=5.0, llm_retries=1)
    out = agent_loop._ask_llm(
        LLMConfig(base_url="https://x/v1", api_key="k", model="m"),
        "hi", "sys", cfg.llm_timeout, cfg.llm_retries)
    assert out.startswith("{") and calls["n"] == 2

    def always_timeout(cfg, messages, system=""):
        raise LLMError("TimeoutError: timed out")

    monkeypatch.setattr(prov, "chat", always_timeout)
    try:
        agent_loop._ask_llm(
            LLMConfig(base_url="https://x/v1", api_key="k", model="m"),
            "hi", "sys", 5.0, 1)
        raise AssertionError("should raise")
    except LLMError:
        pass


def test_no_reference_price_fails_closed(monkeypatch, tmp_path):
    """H-1：px>0 但无独立基准价（bars/计划价均缺）→ fail-closed 拒单。

    事故教训：门禁静默关闭 = 同源自洽盲区；无基准时必须拒，不许放行。
    """
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(max_orders_per_run=3, max_order_value=20000.0))
    res = t._execute_actions(
        actions=[{"action": "buy", "symbol": "600519", "volume": 100,
                  "reason": "无基准", "basis": ["recent_closes"]}],
        summary="", symbols=["600519"], all_bars={},
        latest_prices={"600519": 12.9}, cash=1000000.0, positions={},
        nav_total=1000000.0, dry_run=True, mode="live",
        now=datetime.now().isoformat(), from_plan=False)
    st = res["decisions"][0]["status"]
    assert "fail-closed" in st and "基准价" in st
    assert b.broker.get_order_history(5) == []   # 没有下单


def test_many_holds_are_all_recorded_without_cap(monkeypatch, tmp_path):
    """hold 不是订单，不得被隐藏的单轮处理上限标成“拒绝”（2026-12-16）。

    旧实现 n_cap=max_orders_per_run+5=8 把第 9 条及之后的 hold 标成
    “拒绝：超出单轮处理上限”，制造大量假拒单记录。
    """
    from paper_trading.llm import provider as prov

    plan = {"actions": [{"action": "hold", "symbol": f"60000{i}",
                         "reason": f"h{i}"} for i in range(9)], "summary": "超量"}
    monkeypatch.setattr(prov, "chat", lambda cfg, m, system="": json.dumps(plan))
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(max_orders_per_run=2, max_order_value=20000.0))
    res = t.run(["600519"])
    assert res["ok"]
    ds = res["decisions"]
    assert len(ds) == 9
    assert [d["status"] for d in ds] == ["持有不动"] * 9
    assert not any("超出单轮处理上限" in d["status"] for d in ds)


def test_trades_are_processed_before_holds(monkeypatch, tmp_path):
    """2026-11-23 事故回归：hold 不能挤掉交易，卖单必须排在最前。"""
    from datetime import datetime

    b = _bridge(str(tmp_path), _fresh_bars())
    b.broker.apply_external_fill(
        symbol="600519", direction=1, volume=100, price=10.0,
        commission=5.0, filled_at=datetime.now())
    t = AgentTrader(b, AgentConfig(max_orders_per_run=3, max_order_value=20000.0))
    bars = _fresh_bars()
    actions = [{"action": "hold", "symbol": f"60000{i}", "volume": 0,
                "reason": f"h{i}"} for i in range(7)]
    actions += [
        {"action": "buy", "symbol": "601899", "volume": 100,
         "reason": "买", "basis": ["recent_closes"], "risk_stop": 8.0},
        {"action": "sell", "symbol": "600519", "volume": 100,
         "reason": "卖", "basis": ["recent_closes"]},
    ]
    res = t._execute_actions(
        actions=actions, summary="", symbols=["600519", "601899"],
        all_bars={"600519": bars, "601899": bars},
        latest_prices={"600519": 12.9, "601899": 12.9},
        cash=b.broker.get_cash(),
        positions={p.symbol: p for p in b.broker.get_all_positions()},
        nav_total=1000000.0, dry_run=True, mode="live",
        now=datetime.now().isoformat(), from_plan=True, plan_id=1)

    ds = res["decisions"]
    assert len(ds) == 9
    assert ds[0]["action"] == "sell" and ds[0]["symbol"] == "600519"
    assert "超出单轮处理上限" not in ds[0]["status"]
    buy = [d for d in ds if d["action"] == "buy"][0]
    assert buy["status"] == "试运行通过（未下单）"
    assert not any("超出单轮处理上限" in d["status"] for d in ds)


def test_buy_is_not_dropped_after_eight_or_more_sells(monkeypatch, tmp_path):
    """2026-12-16 修复：旧 n_cap 下标把卖单也算进去，>=8 笔卖单后买单被丢。"""
    from datetime import datetime

    b = _bridge(str(tmp_path), _fresh_bars())
    sold = ["600036", "000001", "600000", "600016", "600028",
            "600030", "600048", "600050", "600104"]
    bars = _fresh_bars()
    for sym in sold:
        b.broker.apply_external_fill(
            symbol=sym, direction=1, volume=100, price=10.0,
            commission=5.0, filled_at=datetime.now())
    actions = [{"action": "sell", "symbol": s, "volume": 100,
                "reason": "卖", "basis": ["recent_closes"]} for s in sold]
    actions.append({"action": "buy", "symbol": "601899", "volume": 100,
                    "reason": "买", "basis": ["recent_closes"], "risk_stop": 8.0})
    t = AgentTrader(b, AgentConfig(max_orders_per_run=3,
                                   max_order_value=20000.0))
    res = t._execute_actions(
        actions=actions, summary="", symbols=["601899"],
        all_bars={sym: bars for sym in sold + ["601899"]},
        latest_prices={sym: 10.0 for sym in sold + ["601899"]},
        cash=b.broker.get_cash(),
        positions={p.symbol: p for p in b.broker.get_all_positions()},
        nav_total=1000000.0, dry_run=True, mode="live",
        now=datetime.now().isoformat(), from_plan=False)
    assert len(res["decisions"]) == len(sold) + 1
    buy = [d for d in res["decisions"] if d["action"] == "buy"][0]
    assert buy["status"] == "试运行通过（未下单）"
    assert not any("超出单轮处理上限" in d["status"]
                   for d in res["decisions"])


def test_condition_gate_rejects_when_no_price():
    """H-4：prices 提供但缺该标的现价 → fail-closed 进 parse_rejected。"""
    from paper_trading.engine.ai_conditions import parse_conditions_verbose

    exp = (datetime.now() + timedelta(days=2)).date().isoformat()
    raw = json.dumps({"conditions": [
        {"symbol": "000792", "side": "sell",
         "cond": {"type": "price_below", "value": 20.0},
         "volume": 100, "expiry": exp},
        {"symbol": "000792", "side": "buy",
         "cond": {"type": "pct_below", "value": 3.0},
         "value": 8000, "expiry": exp}]})
    # 行情失败：空表 → price_* 拒，pct_*（不适用）仍放行
    valid, rejected = parse_conditions_verbose(
        raw, ["000792"], holdings=["000792"], prices={})
    assert not any(v["cond_type"] == "price_below" for v in valid)
    assert any("无法校验尺度" in r["why"] for r in rejected)
    assert any(v["cond_type"] == "pct_below" for v in valid)
    # prices=None（未提供现价表）保持旧行为：兼容手工调用
    valid2, _ = parse_conditions_verbose(
        raw, ["000792"], holdings=["000792"], prices=None)
    assert any(v["cond_type"] == "price_below" for v in valid2)


def test_plan_buy_on_held_symbol_allowed(monkeypatch, tmp_path):
    """H-3 复核：计划对持仓加仓不被“不在股票池”误拒。

    计划 symbols 由 _decision_symbols 生成时已含持仓 → allow_buy 天然覆盖；
    此测试锁定该行为，防止未来改动把加仓路径堵死。
    """
    from paper_trading.llm import provider as prov

    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(max_orders_per_run=3, max_order_value=20000.0))
    buy = {"actions": [{"action": "buy", "symbol": "600519", "volume": 100,
                        "reason": "建仓"}], "summary": "买"}
    monkeypatch.setattr(prov, "chat", lambda cfg, m, system="": json.dumps(buy))
    t.run(["600519"])
    assert b.broker.get_position("600519") is not None
    # 计划再加仓（symbols 含持仓）
    b.broker.save_plan(datetime.now().date().isoformat(), ["600519"], {
        "actions": [{"action": "buy", "symbol": "600519", "volume": 100,
                     "price": None, "price_source": "last_close",
                     "reason": "加仓", "basis": ["recent_closes"]}],
        "summary": "加仓"})
    pend = b.broker.get_pending_plan(datetime.now().date().isoformat())
    bars = {"600519": b.data_db.get_bars("600519", limit=30)}
    res = t._execute_plan(pend, bars, b.price_map(["600519"]))
    st = res["decisions"][0]["status"]
    assert "不在股票池" not in st, f"持仓加仓被误拒：{st}"
    assert b.broker.get_position("600519").total_volume == 200


def test_plan_consumed_before_actions_begin(monkeypatch, tmp_path):
    """T24 P0（Hermes 对抗审查）：**消费必须前移到执行第一句**。

    SIGKILL/SIGTERM 不执行 finally——若消费留在 finally，进程被杀后计划
    残留 pending，下 tick 会重跑已成交动作（重复下单）。本测试在
    _execute_actions **执行期间**探针检查 pending 已为 None：
    消费若回退到 finally（或 try 之后），探针即失败（测试真红）。
    """
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(max_orders_per_run=3, max_order_value=20000.0))
    day = datetime.now().date().isoformat()
    b.broker.save_plan(day, ["600519"], {
        "actions": [{"action": "buy", "symbol": "600519", "volume": 100,
                     "price": None, "price_source": "last_close",
                     "reason": "前移", "basis": ["recent_closes"]}],
        "summary": "消费前移"})
    pend = b.broker.get_pending_plan(day)
    bars = {"600519": b.data_db.get_bars("600519", limit=30)}
    seen = {}

    orig = t._execute_actions

    def spy(**kw):
        seen["pending_during_exec"] = b.broker.get_pending_plan(day)
        return orig(**kw)

    monkeypatch.setattr(t, "_execute_actions", spy)
    t._execute_plan(pend, bars, b.price_map(["600519"]))
    assert seen["pending_during_exec"] is None, \
        "执行期间计划必须已被消费（T24 P0：否则 SIGKILL 下残留 pending 会重复下单）"
    assert b.broker.get_pending_plan(day) is None


def test_plan_consumed_even_if_execution_crashes(monkeypatch, tmp_path):
    """H-5 定案（T8 复核后裁决）：执行崩溃也必须消费计划。

    反向风险更严重：崩溃不消费 → 下 tick 自动重跑 → 已成交动作再执行
    （重复下单）。正确语义 = consume-once + 错误入审计 + 人工重做恢复。
    """
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(max_orders_per_run=3, max_order_value=20000.0))
    day = datetime.now().date().isoformat()
    b.broker.save_plan(day, ["600519"], {
        "actions": [{"action": "buy", "symbol": "600519", "volume": 100,
                     "price": None, "price_source": "last_close",
                     "reason": "崩", "basis": ["recent_closes"]}],
        "summary": "崩溃计划"})
    pend = b.broker.get_pending_plan(day)
    bars = {"600519": b.data_db.get_bars("600519", limit=30)}

    def _boom(order):
        raise RuntimeError("boom")

    monkeypatch.setattr(b.broker, "submit_order", _boom)
    res = t._execute_plan(pend, bars, b.price_map(["600519"]))
    assert res["ok"] is False and "中断" in res["error"]
    assert b.broker.get_pending_plan(day) is None, \
        "崩溃后计划必须被消费（否则下 tick 重跑会重复下单）"
    errs = [o for o in b.broker.get_op_log(20)
            if o["action"] == "ai:decide" and not o["ok"]]
    assert errs, "崩溃必须落 ai:decide 错误审计"
    assert "重复下单" in str(errs[-1]["result"])


def test_agent_dry_run_changes_nothing(monkeypatch, tmp_path):
    from paper_trading.llm import provider as prov

    plan = {"actions": [{"action": "buy", "symbol": "600519",
                         "volume": 100, "price": None, "reason": "试"}], "summary": ""}
    monkeypatch.setattr(prov, "chat", lambda cfg, m, system="": json.dumps(plan))
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig())
    res = t.run(["600519"], dry_run=True)
    assert res["ok"] and "试运行" in res["decisions"][0]["status"]
    assert b.broker.get_position("600519") is None


def test_agent_plan_then_execute(monkeypatch, tmp_path):
    """休盘做计划（不碰账本）→ 开盘执行计划（成交并标记done）。"""
    from paper_trading.llm import provider as prov

    plan = {"actions": [{"action": "buy", "symbol": "600519",
                         "volume": 100, "price": None, "reason": "计划买"}],
            "summary": "休盘计划"}
    monkeypatch.setattr(prov, "chat", lambda cfg, m, system="": json.dumps(plan))
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig())
    r1 = t.run(["600519"], plan_only=True)
    assert r1["ok"] and r1["mode"] == "plan" and r1["plan_id"] > 0
    assert b.broker.get_position("600519") is None  # 做计划不碰账本
    assert b.broker.get_order_history(10) == []
    # 计划写的是下一个交易日，不是今晚；17:15 的 trade 不能提前消费。
    assert r1["plan_date"] > datetime.now().date().isoformat()
    pend = b.broker.get_pending_plan(r1["plan_date"])
    assert pend and pend["status"] == "pending"
    assert b.broker.get_executable_plan(datetime.now().date().isoformat()) is None
    # 模拟目标交易日开盘：执行计划（不再问 LLM）
    bars = {"600519": b.data_db.get_bars("600519", limit=30)}
    latest = b.price_map(["600519"])
    r2 = t._execute_plan(pend, bars, latest)
    assert r2["ok"] and r2.get("from_plan") is True
    assert r2["decisions"][0]["status"].startswith("已成交")
    assert b.broker.get_position("600519").total_volume == 100
    assert b.broker.get_pending_plan(r1["plan_date"]) is None  # 已消费
    # 同日再存计划，旧 pending 自动作废，只剩最新
    b.broker.save_plan(__import__("datetime").date.today().isoformat(),
                       ["600519"], {"actions": [], "summary": "新计划"})
    b.broker.save_plan(__import__("datetime").date.today().isoformat(),
                       ["600519"], {"actions": [], "summary": "更新计划"})
    pend2 = b.broker.get_pending_plan(
        __import__("datetime").date.today().isoformat())
    assert pend2["plan"]["summary"] == "更新计划"


def test_agent_executes_plan_on_stale_bars(monkeypatch, tmp_path):
    """计划执行不受新鲜守卫限制（休盘计划开盘执行正是为此设计）。"""
    import json as _json
    from paper_trading.llm import provider as prov

    monkeypatch.setattr(prov, "chat", lambda cfg, m, system="": _json.dumps(
        {"actions": [], "summary": "不应被调用"}))
    b = _bridge(str(tmp_path), [mkbar("600519", i, 10 + i) for i in range(30)])
    # 手工存一条今日计划（绕过 LLM），bars 是 2024 年旧数据
    b.broker.save_plan(__import__("datetime").date.today().isoformat(), ["600519"],
                       {"actions": [{"action": "buy", "symbol": "600519",
                                     "volume": 100, "reason": "旧计划"}],
                        "summary": "旧", "asof": "2024-01-30"})
    t = AgentTrader(b, AgentConfig())
    res = t.run(["600519"])
    assert res["ok"] and res.get("from_plan") is True
    assert res["decisions"][0]["status"].startswith("已成交")


def test_agent_executes_previous_day_plan(tmp_path):
    """早盘 trade 消费前一交易日计划（plan_date 可以是昨天）。"""
    from datetime import date, timedelta

    b = _bridge(str(tmp_path), _fresh_bars())
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    pid = b.broker.save_plan(yesterday, ["600519"], {
        "actions": [{"action": "buy", "symbol": "600519", "volume": 100,
                     "price": 12.9, "price_source": "last_close",
                     "reason": "昨日计划"}],
        "summary": "昨日计划", "asof": yesterday})
    assert pid > 0
    r = AgentTrader(b, AgentConfig(picks_enabled=False)).run(["600519"])
    assert r["ok"] and r.get("from_plan") is True
    assert r["decisions"][0]["status"].startswith("已成交")
    assert b.broker.get_position("600519").total_volume == 100
    assert b.broker.get_pending_plan(yesterday) is None


def test_agent_plan_backfills_price_from_last_close(monkeypatch, tmp_path):
    """计划里的 buy/sell 必须落定稿收盘价，不能把 null 留给执行链。"""
    from paper_trading.llm import provider as prov

    plan = {"actions": [{"action": "buy", "symbol": "600519", "volume": 100,
                         "price": None, "reason": "计划买"}],
            "summary": "计划"}
    monkeypatch.setattr(prov, "chat", lambda cfg, m, system="": json.dumps(plan))
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(picks_enabled=False))
    r = t.run(["600519"], plan_only=True)
    assert r["ok"] and r["mode"] == "plan"
    pend = b.broker.get_pending_plan(r["plan_date"])
    act = pend["plan"]["actions"][0]
    assert act["price"] == 12.9
    assert act["price_source"] == "last_close"


def test_plan_context_includes_time_anchor_and_today_activity(monkeypatch, tmp_path):
    """Issue #21：计划生成提示必须带日期锚点与当日真实成交事实（防“今日已买入/额度”臆测）。"""
    import json

    from paper_trading.llm import provider as prov

    seen: dict = {}

    def fake(cfg, messages, system=""):
        seen["prompt"] = messages[0]["content"]
        seen["system"] = system
        return json.dumps({"actions": [], "summary": "计划"})

    monkeypatch.setattr(prov, "chat", fake)
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(picks_enabled=False))
    r = t.run(["600519"], plan_only=True)
    assert r["ok"], r
    assert '"time_anchor"' in seen["prompt"]
    assert '"today_activity"' in seen["prompt"]
    assert '"buy_fills": 0' in seen["prompt"]
    assert "时间与额度口径" in seen["system"]
    assert "不得编造已用额度" in seen["system"]


def test_execute_plan_covers_plan_only_symbol_and_applies_cap(monkeypatch, tmp_path):
    """计划新增标的必须在执行上下文补价；否则 0 价会绕过单笔金额上限。"""
    b = _bridge(str(tmp_path),
                [mkbar("600519", 10_000 + i, 1309.69) for i in range(30)])
    today = datetime.now().date().isoformat()
    b.broker.save_plan(today, ["600519"], {
        "actions": [{"action": "buy", "symbol": "600519", "volume": 100,
                     "price": None, "reason": "计划新增"}],
        "summary": "计划新增"})
    t = AgentTrader(b, AgentConfig(max_orders_per_run=3,
                                   max_order_value=20000.0,
                                   picks_enabled=False))
    res = t.run(["000001"])  # 本轮运行池不含 600519
    assert res["ok"] and res.get("from_plan") is True
    assert "超单笔上限" in res["decisions"][0]["status"]
    assert b.broker.get_order_history(10) == []


def test_sell_liquidation_is_not_blocked_by_buy_order_value_cap(tmp_path):
    """卖出清仓不受单笔金额上限：002192 600 股约 2.5 万元，必须能卖。

    2026-12-07 计划 #37 的三笔清仓里，002192 600 股按 41.64 元约 2.5 万，
    旧逻辑用买入的单笔上限拦下 → 计划卖出被静默拒绝。
    """
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(max_orders_per_run=3,
                                   max_order_value=20000.0,
                                   picks_enabled=False))
    pos = Position(symbol="600519", total_volume=2000,
                   available_volume=2000, avg_cost=12.0,
                   last_update=datetime.now())
    res = t._execute_actions(
        actions=[{"action": "sell", "symbol": "600519", "volume": 2000,
                  "price": None, "reason": "清仓"}],
        summary="", symbols=["600519"], all_bars={"600519": _fresh_bars()},
        latest_prices={"600519": 12.9}, cash=1000.0,
        positions={"600519": pos}, nav_total=100000.0,
        dry_run=True, mode="live", now=datetime.now().isoformat(),
        from_plan=True)
    assert res["decisions"][0]["status"] == "试运行通过（未下单）", res


def test_plan_summary_claim_must_match_actions():
    """摘要说买/卖的代码必须在 actions 中真有同方向动作。"""
    from paper_trading.agent.loop import (
        deterministic_plan_summary, plan_summary_issues)

    hold = [{"action": "hold", "symbol": "002215", "volume": 0}]
    issues = plan_summary_issues(
        "今日仅执行1笔买入：诺普信(002215)100股；其余持有", hold)
    assert issues and "002215" in issues[0]
    assert deterministic_plan_summary(hold) == "无买卖；其余持有"

    buy = [{"action": "buy", "symbol": "002215", "volume": 100}]
    assert plan_summary_issues("买入 002215 100 股", buy) == []
    assert "买入002215 100股" in deterministic_plan_summary(buy)


def test_execute_plan_rejects_missing_price(monkeypatch, tmp_path):
    """无最新价、无可信计划价时必须显式拒单，不能把 0 传给撮合。"""
    b = _bridge(str(tmp_path),
                [mkbar("000001", i, 10.0) for i in range(5)])
    today = datetime.now().date().isoformat()
    b.broker.save_plan(today, ["600519"], {
        "actions": [{"action": "buy", "symbol": "600519", "volume": 100,
                     "price": None, "reason": "无价"}],
        "summary": "无价"})
    t = AgentTrader(b, AgentConfig(max_order_value=20000.0))
    res = t.run(["000001"])
    assert res["decisions"][0]["status"] == "拒绝：无有效价格"
    assert b.broker.get_order_history(10) == []


def test_execute_plan_uses_verified_basis_when_latest_missing(monkeypatch, tmp_path):
    """只有 price_source=last_close 的计划价允许在缺最新价时兜底。"""
    b = _bridge(str(tmp_path),
                [mkbar("000001", i, 10.0) for i in range(5)])
    today = datetime.now().date().isoformat()
    b.broker.save_plan(today, ["600519"], {
        "actions": [{"action": "buy", "symbol": "600519", "volume": 100,
                     "price": 10.0, "price_source": "last_close",
                     "reason": "定稿基准价"}],
        "summary": "基准价"})
    t = AgentTrader(b, AgentConfig(max_order_value=20000.0))
    res = t.run(["000001"])
    assert res["decisions"][0]["status"].startswith("已成交")
    assert b.broker.get_position("600519").total_volume == 100


def test_stock_pool_yaml_octal_guard(tmp_path):
    """000333 这类全小数字 YAML 会吞成八进制 int；引号+归一化必须保住原码。"""
    from paper_trading.utils.config import load_config

    f = tmp_path / "c.yaml"
    f.write_text("stock_pool:\n  - \"000333\"\n  - \"000651\"\n  - 600519\n",
                 encoding="utf-8")
    cfg = load_config(str(f))
    assert cfg["stock_pool"] == ["000333", "000651", "600519"]


def test_agent_volume_aliases_and_token_budget(monkeypatch, tmp_path):
    """shares/quantity 别名照收；max_tokens 透传给 provider（推理模型留足答案区）。"""
    from paper_trading.llm import provider as prov

    seen: dict = {}
    plan = {"actions": [
        {"action": "buy", "symbol": "600519", "shares": 100, "reason": "别名1"},
        {"action": "buy", "symbol": "600519", "quantity": 100, "reason": "别名2"},
    ], "summary": "别名测试"}

    def fake(cfg, messages, system=""):
        seen["max_tokens"] = cfg.max_tokens
        seen["extra_body"] = cfg.extra_body
        return json.dumps(plan)

    monkeypatch.setattr(prov, "chat", fake)
    b = _bridge(str(tmp_path), _fresh_bars())
    t = AgentTrader(b, AgentConfig(max_orders_per_run=3, max_order_value=20000.0,
                                  llm_max_tokens=4096, llm_thinking="disabled"))
    res = t.run(["600519"], dry_run=True)
    assert seen["max_tokens"] == 4096
    assert seen["extra_body"] == {"thinking": {"type": "disabled"}}
    assert res["ok"]
    assert all("试运行通过" in d["status"] for d in res["decisions"])


def test_agent_prompt_includes_thesis(monkeypatch, tmp_path):
    """母库论点/卖出条件必须进 prompt（打法对齐的证据）。"""
    import sqlite3

    from paper_trading.llm import provider as prov

    mdir = tmp_path / "sd"
    (mdir / "data" / "db").mkdir(parents=True)
    (mdir / "src").mkdir()
    c = sqlite3.connect(str(mdir / "data" / "db" / "stock_dashboard.db"))
    c.execute("CREATE TABLE watchlist_thesis (code TEXT, core_thesis TEXT,"
              " sell_conditions TEXT)")
    c.execute("INSERT INTO watchlist_thesis VALUES "
              "('600519','好公司','跌破MA20卖出')")
    c.commit()
    c.close()
    monkeypatch.setenv("STOCK_DASHBOARD_DIR", str(mdir))
    seen: dict = {}

    def fake(cfg, messages, system=""):
        seen["prompt"] = messages[0]["content"]
        seen["system"] = system
        return json.dumps({"actions": [], "summary": "x"})

    monkeypatch.setattr(prov, "chat", fake)
    b = _bridge(str(tmp_path), _fresh_bars())
    AgentTrader(b, AgentConfig()).run(["600519"], dry_run=True)
    assert "跌破MA20卖出" in seen["prompt"]
    assert "基本面一票否决" in seen["system"]


def test_price_map_covers_positions_outside_pool(monkeypatch, tmp_path):
    """持仓不在 run 池里也要按现价计入 NAV（否则持仓归零误触发熔断）。"""
    import paper_trading.cli as hb
    from paper_trading.models import Order, OrderType

    f1 = tempfile.mktemp(suffix=".db", dir=str(tmp_path))
    f2 = tempfile.mktemp(suffix=".db", dir=str(tmp_path))
    b = hb.TradingBridge(data_db=f1, account_db=f2, config_path="/nonexistent.yaml",
                        secrets_path=str(tmp_path / "s.json"))
    b.data_db.upsert_bars([mkbar("600519", i, 10.0) for i in range(5)])
    b.data_db.upsert_bars([mkbar("000001", i, 20.0) for i in range(5)])
    # 持仓 600519，但 run 池里只有 000001
    b.broker.submit_order(Order(symbol="600519", direction=1, volume=100,
                                order_type=OrderType.LIMIT, limit_price=10.0))
    m = b.price_map(["000001"])
    assert m["000001"] == 20.0 and m["600519"] == 10.0  # 持仓按现价，不归零
    nav = b.broker.get_nav(m)
    assert nav.market_value == 1000.0

def test_agent_basis_ai_trade_strategy_alias():
    """`ai_trade_strategy.*` 是 screening 下同一数据域的简写，规范化后应可审计。"""
    from paper_trading.agent.loop import _basis_known, _normalize_basis

    basis, err = _normalize_basis(["ai_trade_strategy.signal",
                                   "ai_trade_strategy.buy_zone"])
    assert err == ""
    assert basis == ["screening.ai_trade_strategy.signal",
                     "screening.ai_trade_strategy.buy_zone"]
    assert all(_basis_known(x) for x in basis)
