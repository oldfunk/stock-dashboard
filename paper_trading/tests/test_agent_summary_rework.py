"""issue #11：决策摘要一致性校验 + AI 返工（只改文案，不改动作）。"""
from types import SimpleNamespace

import paper_trading.agent.loop as loop


DECIDED = [
    {"action": "sell", "symbol": "000792", "volume": 400,
     "status": "已成交 @22.89", "filled_price": 22.89},
    {"action": "sell", "symbol": "603979", "volume": 100,
     "status": "已成交 @49.29", "filled_price": 49.29},
    {"action": "hold", "symbol": "000848", "volume": 0,
     "status": "持有不动"},
]

BAD_SUMMARY = (
    "持有盐湖股份、金诚信和承德露露等待目标价，新买入兴业银锡布局有色金属板块，"
    "现金占比84%保持充足流动性；未执行：000426（母策略信号=HOLD（仅 BUY 允许买）"
)


def _cfg(attempts=1):
    return SimpleNamespace(summary_rework_attempts=attempts,
                           llm_timeout=1.0, llm_retries=0)


def test_summary_flags_buy_without_fill():
    issues = loop.summary_issues(BAD_SUMMARY, DECIDED)
    assert issues
    assert "新买入" in issues[0]


def test_summary_ok_when_buy_filled():
    decided = DECIDED + [
        {"action": "buy", "symbol": "601899", "volume": 400,
         "status": "已成交 @24.90", "filled_price": 24.90},
    ]
    assert loop.summary_issues("买入601899，卖出000792", decided) == []


def test_summary_ignores_planned_and_rejected_buy():
    assert loop.summary_issues("等待买入机会，现金充足", DECIDED) == []
    assert loop.summary_issues("未执行买入000426", DECIDED) == []


def test_summary_flags_sell_without_fill():
    assert loop.summary_issues("已卖出600036", DECIDED)


def test_deterministic_summary_reflects_status():
    out = loop.deterministic_summary(DECIDED)
    assert "卖出000792" in out and "已成交" in out
    assert "持有000848" in out
    decided = DECIDED + [
        {"action": "buy", "symbol": "000426", "volume": 100,
         "status": "拒绝：母策略信号 HOLD"},
    ]
    out2 = loop.deterministic_summary(decided)
    assert "未执行买入000426" in out2


def test_finalize_no_issue_does_not_call_llm(monkeypatch):
    called = []

    def fake(*a, **k):
        called.append(1)
        return '{"summary": "不应调用"}'

    monkeypatch.setattr(loop, "_ask_llm", fake)
    summary, meta = loop.finalize_summary(
        "卖出000792（已成交 @22.89）", DECIDED,
        llm_cfg=object(), agent_cfg=_cfg())
    assert called == []
    assert summary.startswith("卖出000792")
    assert meta["source"] == "llm"


def test_finalize_rework_success(monkeypatch):
    monkeypatch.setattr(
        loop, "_ask_llm",
        lambda *a, **k: '{"summary": "卖出000792、603979，持有000848"}')
    summary, meta = loop.finalize_summary(
        BAD_SUMMARY, DECIDED, llm_cfg=object(), agent_cfg=_cfg())
    assert summary == "卖出000792、603979，持有000848"
    assert meta["source"] == "llm_reworked"
    assert meta["attempts"] == 1
    assert meta["issues"] == []


def test_finalize_rework_failure_falls_back(monkeypatch):
    monkeypatch.setattr(loop, "_ask_llm", lambda *a, **k: "not json")
    summary, meta = loop.finalize_summary(
        BAD_SUMMARY, DECIDED, llm_cfg=object(), agent_cfg=_cfg())
    assert meta["source"] == "deterministic_fallback"
    assert "卖出000792" in summary
    assert "新买入" not in summary


def test_finalize_rework_is_bounded(monkeypatch):
    calls = []

    def fake(*a, **k):
        calls.append(1)
        return '{"summary": "新买入兴业银锡"}'   # 仍不一致

    monkeypatch.setattr(loop, "_ask_llm", fake)
    summary, meta = loop.finalize_summary(
        BAD_SUMMARY, DECIDED, llm_cfg=object(), agent_cfg=_cfg(attempts=2))
    assert len(calls) == 2
    assert meta["source"] == "deterministic_fallback"
    assert "新买入" not in summary


def test_finalize_without_llm_config_uses_fallback():
    summary, meta = loop.finalize_summary(
        BAD_SUMMARY, DECIDED, llm_cfg=None, agent_cfg=_cfg())
    assert meta["source"] == "deterministic_fallback"
    assert "卖出000792" in summary

def test_summary_accepts_queued_buy():
    """“买入 X 已入队待执行”是准确状态，不应触发返工。"""
    decided = [{"action": "buy", "symbol": "002192", "volume": 200,
                "status": "已入意图队列（新线执行）：x"}]
    assert loop.summary_issues("买入002192已入队待执行", decided) == []
