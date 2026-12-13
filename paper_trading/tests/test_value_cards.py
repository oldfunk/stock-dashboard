"""价值研究卡（只读）：安全边际/估值分位/质量/数据缺口。"""
from __future__ import annotations

import json

from paper_trading.strategy.value_cards import build_value_cards


class _Mother:
    def screening_detail(self):
        rows = [
            {"code": "002648", "name": "卫星化学", "score": 74.6,
             "pe": 8.09, "pb": 2.11, "roe": 6.14, "dividend_yield": 1.96,
             "ai_trade_strategy": json.dumps({
                 "signal": "BUY", "buy_zone": "25-30元",
                 "stop_loss": "ROE<5%", "target_price": "44元",
                 "take_profit": "44元减仓"}), "ai_failed": 0},
            {"code": "601899", "name": "紫金矿业", "score": 89.7,
             "pe": 9.22, "pb": 2.5, "roe": 10.35,
             "ai_trade_strategy": json.dumps({
                 "signal": "AVOID", "buy_zone": "8-14元",
                 "target_price": "14.02元"}), "ai_failed": 0},
            {"code": "600989", "name": "宝丰能源", "score": 85.7,
             "pe": 9.26, "pb": 1.8, "roe": 7.28,
             "ai_trade_strategy": "{}", "ai_failed": 0},
        ]
        return {"available": True, "source": "mother:screening_result",
                "asof": "2026-12-11", "data": {"rows": rows}}

    def value_snapshot(self, codes):
        return {"available": True, "source": "mother:stock_snapshot",
                "asof": "2026-12-11",
                "data": {
                    "002648": {"current_price": 25.49, "sector": "化工"},
                    "601899": {"current_price": 24.76, "sector": "有色"},
                    "600989": {"current_price": 21.1, "sector": "化工"},
                }}

    def financial_summary(self, codes):
        out = {}
        for c in codes:
            out[c] = {"available": True, "source": "mother:financial_summary",
                      "stale": False,
                      "data": {"roe_5y_avg": 21.9, "debt_ratio_latest": 51.7,
                               "ocf_latest": 2.85}}
        out["601899"]["data"] = {"roe_5y_avg": 12.0,
                                 "debt_ratio_latest": 80.0, "ocf_latest": 1.0}
        return out

    def dividend(self, codes):
        return {c: {"available": True, "source": "mother:dividend_annual",
                    "data": [{"report_date": "2025-12-31",
                              "cash_per_share": 0.5,
                              "reported_yield": 1.96}]}
                for c in codes}

    def analysis_reports(self, codes):
        data = {}
        for c in codes:
            if c == "002648":
                data[c] = {"available": True, "asof": "2026-12-11",
                           "stale": False, "intrinsic_value": {
                               "conservative": "30亿", "base_case": "44亿",
                               "optimistic": "60亿",
                               "margin_of_safety": "20.0%"},
                           "price_tiers": {
                               "conservative": {"range": "18-22元"},
                               "moderate": {"range": "25-30元"},
                               "aggressive": {"range": "30-35元"}},
                           "moat_avg": 3.2, "moat_scores": [3, 3, 4],
                           "management": {"summary": "稳健"},
                           "info_grade": "B", "veto_flags": [],
                           "mirror_test_passed": True, "verdict": "通过"}
            elif c == "601899":
                data[c] = {"available": True, "asof": "2026-12-11",
                           "stale": False, "intrinsic_value": {
                               "margin_of_safety": "-30.0%"},
                           "price_tiers": {
                               "conservative": {"range": "8-10元"},
                               "moderate": {"range": "10-12元"},
                               "aggressive": {"range": "12-14元"}},
                           "moat_avg": 2.0, "info_grade": "C",
                           "veto_flags": ["greater_fool_required"],
                           "mirror_test_passed": False, "verdict": "不通过"}
        return {"available": True, "source": "mother:screening_result",
                "data": data}


def test_value_cards_core_math_and_flags():
    out = build_value_cards(["002648", "601899", "600989"],
                            mother=_Mother())
    assert out["available"] is True
    items = {x["symbol"]: x for x in out["items"]}
    a = items["002648"]
    assert a["signal"] == "BUY"
    assert a["zone_position"] == "in"
    assert a["target_price"] == 44.0
    assert a["target_discount_pct"] == round((44 - 25.49) / 44, 4)
    assert a["pe_pct_pool"] == 0.0
    assert "quality_below_bar" not in a["flags"]
    assert a["analysis_available"] is True
    assert a["analysis"]["margin_of_safety"] == 0.2
    assert a["analysis"]["price_tier_position"] == "moderate"
    assert a["analysis"]["moat_avg"] == 3.2
    b = items["601899"]
    assert b["zone_position"] == "above"
    assert b["zone_gap_pct"] > 0.5
    assert "price_above_zone_50pct" in b["flags"]
    assert "负债率>70" in b["quality_flags"]
    assert "negative_margin_of_safety" in b["flags"]
    assert "moat_weak" in b["flags"]
    assert "info_grade_C" in b["flags"]
    assert "veto_triggered" in b["flags"]
    assert b["analysis"]["price_tier_position"] == "above_aggressive"
    c = items["600989"]
    assert c["signal"] is None and "signal_missing" in c["flags"]
    assert "buy_zone_missing" in c["flags"]
    assert out["summary"]["buy"] == 1
    assert out["summary"]["avoid"] == 1
    assert out["summary"]["empty"] == 1


def test_value_cards_unavailable():
    class _Bad:
        def screening_detail(self):
            return {"available": False, "note": "no mother"}
    out = build_value_cards(["600519"], mother=_Bad())
    assert out["available"] is False and "no mother" in out["reason"]
