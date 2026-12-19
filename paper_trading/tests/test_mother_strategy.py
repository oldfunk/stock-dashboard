"""母项目价值策略闸门（2026-11-19）。

守两件事：
1. `parse_price_zone` 只认价格区间，市值口径不许误判；
2. 买入闸门 fail-closed：HOLD/AVOID/过期/缺分析/超出区间一律拒绝，
   真实事故形状（601899 HOLD、区间 8-12、现价 23.88）必须被杀掉。
"""

from datetime import date
from types import SimpleNamespace

import pytest

from paper_trading.agent.loop import AgentTrader
from paper_trading.agent.mother_strategy import (
    buy_violation,
    parse_price_zone,
    ref_text,
    refs_from_screening,
)

REFS = {
    "601899": {"signal": "HOLD", "buy_zone": "8-12", "stop_loss": "跌破7元",
               "target_price": "18-20", "score": 89.7, "ai_failed": False},
    "002558": {"signal": "BUY", "buy_zone": "18-22元", "stop_loss": "跌破15元",
               "target_price": "25", "score": 70.5, "ai_failed": False},
    "000426": {"signal": "BUY", "buy_zone": "300-320亿市值", "stop_loss": "ROE",
               "target_price": "", "score": 84.5, "ai_failed": False},
    "000792": {"signal": "HOLD", "buy_zone": "18-20元", "stop_loss": "跌破15元",
               "target_price": "", "score": 96.2, "ai_failed": False},
    "002192": {"signal": "AVOID", "buy_zone": "低于15元", "stop_loss": "10元",
               "target_price": "", "score": 95.0, "ai_failed": False},
    "920000": {"signal": "", "buy_zone": "", "stop_loss": "",
               "target_price": "", "score": 0, "ai_failed": True},
}


# ── 区间解析 ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text, expect", [
    ("8-12", (8.0, 12.0)),
    ("18-22元", (18.0, 22.0)),
    ("8~12", (8.0, 12.0)),
    ("低于15元", (None, 15.0)),
    ("8元以下", (None, 8.0)),
    ("≥20元", (20.0, None)),
])
def test_parse_price_zone(text, expect):
    assert parse_price_zone(text) == expect


@pytest.mark.parametrize("text", ["300-320亿市值", "", None, "合理区间", "看情况"])
def test_parse_price_zone_rejects_non_price(text):
    assert parse_price_zone(text) is None


@pytest.mark.parametrize("text, expect", [
    # 2026-12-13 母侧审计从生产 386 种 buy_zone 文本里挑出的真实形状
    ("2.37元/股以下", (None, 2.37)),
    ("5.5-6.5元（市值50亿）", (5.5, 6.5)),
    ("7.0 - 8.0 元（对应市值约 600-700亿）", (7.0, 8.0)),
    ("低于系统估值基准9.33元", (None, 9.33)),
    ("每股不超过15元", (None, 15.0)),
    ("低于每股9.33元，更偏好6.94元附近", (None, 9.33)),
    ("PB<1.5或PE<8对应约14元以下", (None, 14.0)),
    ("PE低于6倍，对应股价约15元以下", (None, 15.0)),
    ("市值90-100亿对应股价约16-18元区间分批观察", (16.0, 18.0)),
])
def test_parse_price_zone_real_mother_shapes(text, expect):
    assert parse_price_zone(text) == expect


@pytest.mark.parametrize("text", [
    "N/A", "无买入区间", "不适用", "暂不建议买入", "暂无，待数据补全",
    "暂无买入区间，仅在跌破4元/股时重新评估",
    "当前不建议买入，若跌破系统保守估值12.45元/股可重新评估",
    "PE 8-12", "PB 2.5-2.8 之间", "PE低于10倍或钴价企稳时",
    "PE8-12", "PE8-12元", "PE8~12", "PB2.5-2.8", "8-12倍",
    "ROE回复至15%以上且OCF明显改善时考虑", "数据不足",
    "观望，不设买入区间",
])
def test_parse_price_zone_rejects_placeholders_and_valuations(text):
    assert parse_price_zone(text) is None


@pytest.mark.parametrize("text, expect", [
    # Issue #19 修复时保护：估值标签在远处、价格标签在近处，不能误伤
    ("PE低于6倍，对应股价约15元以下", (None, 15.0)),
    ("PB<1.5或PE<8对应约14元以下", (None, 14.0)),
    ("55-60元（对应PE 12-13倍）", (55.0, 60.0)),
    ("6.5-7.0元(对应PE 10-11倍、PB 1.4-1.5倍)", (6.5, 7.0)),
])
def test_parse_price_zone_keeps_explicit_price_with_distant_valuation(text, expect):
    assert parse_price_zone(text) == expect


def test_classify_buy_zone_matrix():
    from paper_trading.agent.mother_strategy import classify_buy_zone

    assert classify_buy_zone("5.5-6.5元（市值50亿）")[0] == "price"
    assert classify_buy_zone("300-320亿市值")[0] == "market_cap"
    assert classify_buy_zone("PE 8-12")[0] == "invalid"
    assert classify_buy_zone("N/A")[0] == "invalid"
    assert classify_buy_zone("")[0] == "invalid"


@pytest.mark.parametrize("zone", [
    "N/A", "暂无", "PE 8-12", "PE8-12", "PB2.5-2.8",
    "5.5-6.5元（市值50亿）",
])
def test_buy_violation_rejects_invalid_or_mixed_zone(zone):
    refs = {"002558": {**REFS["002558"], "buy_zone": zone}}
    why = buy_violation("002558", 18.27, refs)
    assert why, f"{zone!r} 必须 fail-closed"
    assert ("无效" in why) or ("不在" in why) or ("偏离" in why)


# ── 买入闸门 ──────────────────────────────────────────────────────────────

def test_hold_signal_is_rejected():
    """真实事故：母分析 HOLD，子项目却买。"""
    why = buy_violation("601899", 23.88, REFS, asof="2026-11-19",
                        today="2026-11-19")
    assert why and "HOLD" in why


def test_avoid_signal_is_rejected():
    why = buy_violation("000792", 21.43, {"000792": {**REFS["000792"],
                                                      "signal": "AVOID"}})
    assert why and "AVOID" in why


def test_buy_outside_zone_is_rejected():
    why = buy_violation("601899", 23.88, REFS)  # 先改成 BUY 才能测区间
    assert why and "HOLD" in why
    refs = {"601899": {**REFS["601899"], "signal": "BUY"}}
    why = buy_violation("601899", 23.88, refs)
    assert why and "买入区间" in why


def test_buy_inside_zone_passes():
    assert buy_violation("002558", 18.27, REFS) is None


def test_buy_without_zone_is_rejected_as_data_issue():
    refs = {"002558": {**REFS["002558"], "buy_zone": ""}}
    why = buy_violation("002558", 18.27, refs)
    assert why and "区间缺失" in why


def test_far_zone_is_flagged_as_data_issue():
    refs = {"601899": {**REFS["601899"], "signal": "BUY",
                       "buy_zone": "8-14"}}
    why = buy_violation("601899", 24.76, refs)
    assert why and "偏离过大" in why and "买入区间" in why


def test_marketcap_zone_only_checks_signal():
    """市值口径无法对价：BUY 放行，非 BUY 仍拒。"""
    assert buy_violation("000426", 19.81, REFS) is None
    refs = {"000426": {**REFS["000426"], "signal": "HOLD"}}
    assert buy_violation("000426", 19.81, refs)


def test_missing_or_failed_analysis_is_rejected():
    assert buy_violation("999999", 10.0, REFS)
    assert buy_violation("920000", 10.0, REFS)


def test_stale_analysis_is_rejected():
    why = buy_violation("002558", 18.27, REFS, asof="2026-11-10",
                        today="2026-11-19")
    assert why and "过期" in why


# ── 引用文本 ──────────────────────────────────────────────────────────────

def test_refs_from_screening_parses_json_string():
    block = {"rows": [{"code": "601899", "score": 89.7,
                       "ai_trade_strategy": '{"signal":"HOLD","buy_zone":"8-12"}',
                       "ai_failed": 0}]}
    refs = refs_from_screening(block)
    assert refs["601899"]["signal"] == "HOLD"
    assert refs["601899"]["buy_zone"] == "8-12"
    assert refs["601899"]["take_profit"] == ""
    assert refs["601899"]["confidence"] == ""


def test_refs_from_screening_accepts_detail_wrapper():
    """真实返回是 block 包装：rows 在 data.rows（2026-11-19 实测踩过一次）。"""
    block = {"source": "mother:screening_result", "asof": "2026-11-19",
             "data": {"rows": [{"code": "601899", "score": 89.7,
                                "ai_trade_strategy": {"signal": "HOLD",
                                                      "buy_zone": "8-12"},
                                "ai_failed": 0}]}}
    refs = refs_from_screening(block)
    assert refs["601899"]["signal"] == "HOLD"


def test_ref_text_marks_missing_and_failed():
    text = ref_text(REFS, ["601899", "920000", "999999"])
    assert "601899：HOLD" in text
    assert "分析缺失/失败" in text
    assert "无该标的最新分析" in text


# ── 接线：只有母方案才走闸门 ──────────────────────────────────────────────

def test_mother_block_only_for_mother_scheme():
    t = AgentTrader.__new__(AgentTrader)
    t.bridge = SimpleNamespace(scheme=SimpleNamespace(source="mother"))
    # asof 必须用今天：闸门按 real today 判过期，写死 11-19 会变成定时炸弹
    # （同 test_bar_source 周末假红那类问题）。
    t._mother_refs = lambda: (REFS, date.today().isoformat())
    assert t._mother_block("601899", 23.88)
    assert t._mother_block("002558", 18.27) is None

    t.bridge = SimpleNamespace(scheme=SimpleNamespace(source="general"))
    assert t._mother_block("601899", 23.88) is None


# ── 持仓 AVOID 强制离场 ──────────────────────────────────────────────────

def _pos(sym, avail):
    return SimpleNamespace(symbol=sym, available_volume=avail)


def _mother_trader():
    t = AgentTrader.__new__(AgentTrader)
    t.bridge = SimpleNamespace(scheme=SimpleNamespace(source="mother"))
    t._mother_refs = lambda: (REFS, "2026-11-19")
    return t


def test_avoid_holding_gets_forced_sell():
    """002192 母分析 AVOID：即使模型写 hold，代码层也补全量卖出。"""
    out = _mother_trader()._mother_avoid_sells(
        positions={"002192": _pos("002192", 200),
                   "000792": _pos("000792", 400)},
        actions=[{"action": "hold", "symbol": "000792"}])
    assert len(out) == 1
    assert out[0]["symbol"] == "002192"
    assert out[0]["volume"] == 200
    assert "AVOID" in out[0]["reason"]


def test_existing_sell_is_not_duplicated():
    out = _mother_trader()._mother_avoid_sells(
        positions={"002192": _pos("002192", 200)},
        actions=[{"action": "sell", "symbol": "002192", "volume": 200}])
    assert out == []


def test_t1_zero_available_is_skipped():
    out = _mother_trader()._mother_avoid_sells(
        positions={"002192": _pos("002192", 0)}, actions=[])
    assert out == []


def test_hold_signal_does_not_force_sell():
    out = _mother_trader()._mother_avoid_sells(
        positions={"000792": _pos("000792", 400)}, actions=[])
    assert out == []


def test_general_scheme_never_forces_sell():
    t = AgentTrader.__new__(AgentTrader)
    t.bridge = SimpleNamespace(scheme=SimpleNamespace(source="general"))
    t._mother_refs = lambda: (REFS, "2026-11-19")
    assert t._mother_avoid_sells(
        positions={"002192": _pos("002192", 200)}, actions=[]) == []


# ── 计划整备：过滤违规买入 + AVOID 持仓改卖 ──────────────────────────────

from paper_trading.agent.mother_strategy import clean_mother_actions  # noqa: E402


def test_clean_plan_rejects_hold_signal_buy():
    clean, rejected, forced = clean_mother_actions(
        [{"action": "buy", "symbol": "601899", "volume": 100, "price": 23.88}],
        REFS, asof="2026-11-19", today="2026-11-19", available={})
    assert clean == [] and forced == []
    assert len(rejected) == 1 and "HOLD" in rejected[0]["reject_reason"]


def test_clean_plan_keeps_valid_buy_and_turns_avoid_hold_into_sell():
    clean, rejected, forced = clean_mother_actions(
        [{"action": "buy", "symbol": "002558", "volume": 100, "price": 18.27},
         {"action": "hold", "symbol": "002192", "volume": 0}],
        REFS, asof="2026-11-19", today="2026-11-19",
        available={"002192": 200})
    assert rejected == []
    assert forced == ["002192"]
    assert any(a["action"] == "buy" and a["symbol"] == "002558" for a in clean)
    sells = [a for a in clean if a["action"] == "sell"]
    assert len(sells) == 1 and sells[0]["volume"] == 200


def test_clean_plan_appends_sell_when_avoid_holding_absent():
    clean, _, forced = clean_mother_actions(
        [{"action": "hold", "symbol": "000792", "volume": 0}],
        REFS, asof="2026-11-19", today="2026-11-19",
        available={"002192": 200})
    assert forced == ["002192"]
    assert [a["symbol"] for a in clean if a["action"] == "sell"] == ["002192"]


def test_clean_plan_rejects_buy_without_price():
    clean, rejected, _ = clean_mother_actions(
        [{"action": "buy", "symbol": "002558", "volume": 100, "price": None}],
        REFS, asof="2026-11-19", today="2026-11-19", available={})
    assert clean == [] and "无有效价格" in rejected[0]["reject_reason"]


def test_clean_plan_buy_limit_excludes_sells():
    """执行层 max_orders_per_run 只计买单，卖单不能挤掉买入额度（2026-12-16）。"""
    actions = [
        {"action": "sell", "symbol": "002192", "volume": 200},
        {"action": "buy", "symbol": "002558", "volume": 100, "price": 18.27},
        {"action": "buy", "symbol": "000426", "volume": 100, "price": 19.81},
    ]
    clean, rejected, _ = clean_mother_actions(
        actions, REFS, asof="2026-11-19", today="2026-11-19",
        available={"002192": 200}, max_orders=2)
    assert [a["action"] for a in clean] == ["sell", "buy", "buy"]
    assert rejected == []
    # 买单上限仍然生效
    clean2, rejected2, _ = clean_mother_actions(
        actions, REFS, asof="2026-11-19", today="2026-11-19",
        available={"002192": 200}, max_orders=1)
    assert [a["action"] for a in clean2] == ["sell", "buy"]
    assert len(rejected2) == 1 and "笔数上限" in rejected2[0]["reject_reason"]


def test_clean_plan_orders_sells_before_buys_even_if_llm_lists_buy_first():
    """计划自洽 ≠ 执行自洽：执行层按顺序扣 max_orders，卖单必须排前面。

    2026-11-20 复核发现：旧 clean_mother_actions 只按 n_sell 给买单留额度，
    但输出顺序仍是 LLM 原序；若 LLM 先买后卖，买单会先吃掉 max_orders，
    AVOID 强制卖出在执行层被上限挡掉。
    """
    clean, _, _ = clean_mother_actions(
        [{"action": "buy", "symbol": "002558", "volume": 100, "price": 18.27},
         {"action": "sell", "symbol": "002192", "volume": 200}],
        REFS, asof="2026-11-19", today="2026-11-19",
        available={"002192": 200}, max_orders=2)
    assert [a["action"] for a in clean] == ["sell", "buy"]


def test_execute_actions_wires_mother_gate_and_avoid_sell():
    """源码级钉接线：买入闸门、卖出纪律与 AVOID 补卖必须在 _execute_actions 里。

    纯函数用例无法发现"接线被删"——这正是 11-19 复审抓到的自证缺口。
    """
    import inspect

    from paper_trading.agent.loop import AgentTrader

    src = inspect.getsource(AgentTrader._execute_actions)
    assert "_mother_block(sym, px)" in src
    assert "_mother_sell_block(sym, px, exit_type)" in src
    assert "_mother_avoid_sells(" in src


# ── 卖出纪律（Issue #21：BUY/区间内臆测额度清仓必须拒绝） ────────────────

from paper_trading.agent.mother_strategy import classify_exit_type, sell_violation  # noqa: E402

BUY_REF = {"002215": {
    "signal": "BUY", "buy_zone": "5.50-7.00元", "stop_loss": "4.18元",
    "target_price": "7.78", "take_profit": "7.78", "ai_failed": False,
}}


def test_sell_violation_rejects_regular_clear_on_buy_signal():
    why = sell_violation("002215", 6.79, BUY_REF, exit_type="mother_avoid",
                         asof="2026-12-15", today="2026-12-16")
    assert why and "BUY" in why and "非 AVOID" in why
    assert sell_violation("002215", 6.79, BUY_REF, exit_type="rebalance") is not None


def test_sell_violation_allows_protective_exits_and_avoid():
    assert sell_violation("002215", 4.10, BUY_REF, exit_type="stop_loss") is None
    assert "止损未触发" in sell_violation(
        "002215", 6.79, BUY_REF, exit_type="stop_loss")
    assert sell_violation("002215", 7.80, BUY_REF, exit_type="take_profit") is None
    assert "止盈未触发" in sell_violation(
        "002215", 6.00, BUY_REF, exit_type="take_profit")
    assert sell_violation("002215", 6.79, BUY_REF, exit_type="thesis_break") is None
    assert sell_violation("002192", 6.00, REFS, exit_type="mother_avoid") is None


def test_clean_plan_rejects_quota_clear_keeps_hold():
    refs = {"002215": {**BUY_REF["002215"], "buy_zone": "5.50-7.00元"}}
    actions = [
        {"action": "sell", "symbol": "002215", "volume": 100, "price": 6.79,
         "exit_type": "mother_avoid",
         "reason": "母信号BUY且现价在区间内，但今日已用1笔买入额度，选择清仓离场"},
        {"action": "hold", "symbol": "002215", "volume": 0, "reason": "持有"},
    ]
    clean, rejected, forced = clean_mother_actions(
        actions, refs, asof="2026-12-15", today="2026-12-16",
        available={"002215": 100}, prices={"002215": 6.79})
    assert forced == []
    assert all(a["action"] != "sell" for a in clean)
    assert len(rejected) == 1 and "母策略信号=BUY" in rejected[0]["reject_reason"]


def test_clean_plan_uses_canonical_price_not_llm_self_report():
    refs = {"002648": {"signal": "BUY", "buy_zone": "25-30",
                       "stop_loss": "23", "target_price": "", "ai_failed": False}}
    a = {"action": "buy", "symbol": "002648", "volume": 100, "price": 24.21}
    clean, rejected, _ = clean_mother_actions(
        [a], refs, asof="2026-12-11", today="2026-12-14",
        prices={"002648": 25.82})
    assert len(clean) == 1 and rejected == []
    a2 = {"action": "buy", "symbol": "002648", "volume": 100, "price": 26.0}
    clean2, rejected2, _ = clean_mother_actions(
        [a2], refs, asof="2026-12-11", today="2026-12-14",
        prices={"002648": 31.0})
    assert clean2 == [] and "不在母策略买入区间" in rejected2[0]["reject_reason"]
    clean3, rejected3, _ = clean_mother_actions(
        [a2], refs, asof="2026-12-11", today="2026-12-14", prices={})
    assert clean3 == [] and "无有效价格" in rejected3[0]["reject_reason"]


def test_mother_sell_block_helper_and_wiring():
    t = AgentTrader.__new__(AgentTrader)
    t.bridge = SimpleNamespace(scheme=SimpleNamespace(source="mother"))
    t._mother_refs = lambda: (BUY_REF, date.today().isoformat())
    why = t._mother_sell_block("002215", 6.79, "mother_avoid")
    assert why and "BUY" in why
    assert classify_exit_type({"exit_type": "清仓"}, 6.79) == "rebalance"


def test_plan_claim_issues_flags_quota_and_today_claims():
    from paper_trading.agent.loop import plan_claim_issues

    acts = [{"action": "sell", "symbol": "002215",
             "reason": "今日已用1笔买入额度，清仓离场"}]
    issues = plan_claim_issues("今日已买入 002215 100股", acts, buys_today=0)
    assert len(issues) == 2
    assert all("0 笔" in x for x in issues)
    assert plan_claim_issues("正常持有", [], buys_today=0) == []
