"""方案分工：:8080 通用自主 vs :8081 母项目价值手册。"""
from __future__ import annotations

from paper_trading.strategy.general_playbook import GENERAL_RULES
from paper_trading.strategy.mother_playbook import MOTHER_VALUE_RULES


def test_mother_value_playbook_has_safety_margin_and_signals():
    for kw in ("完全遵循母项目", "不另设", "signal=BUY", "buy_zone",
               "AVOID", "stop_loss", "take_profit", "不额外设最短持有期",
               "moat_weak"):
        assert kw in MOTHER_VALUE_RULES, kw


def test_general_playbook_is_advisory_not_forced():
    assert "节奏建议（默认非强制）" in GENERAL_RULES
    assert "周频调仓（立项口径）" not in GENERAL_RULES
    assert "rebalance_enabled" in GENERAL_RULES
    assert "风格自主" in GENERAL_RULES and "style" in GENERAL_RULES
    assert "质量/现金流优先" in GENERAL_RULES


def test_mother_scheme_uses_value_playbook(monkeypatch):
    import paper_trading.strategy.schemes as s

    monkeypatch.setattr(s, "_mother_ok", lambda: True)
    m = s.mother_scheme()
    assert m is not None
    assert m.rules == MOTHER_VALUE_RULES
    assert "价值投资执行手册" in m.rules
    assert m.universe_source == "screening"
    assert m.universe_limit == 20        # 对齐母项目 selected_for_ai=20，避免漏 rank18/20 BUY
