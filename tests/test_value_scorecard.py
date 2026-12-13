"""价值信号成绩单：按 signal/confidence 聚合前向超额（只读）。"""
from __future__ import annotations

import json

from paper_trading.strategy.value_scorecard import build_value_scorecard


class _Mother:
    def outcome_samples(self, *, benchmark="sh000300", since=None):
        return {"available": True, "source": "mother:analysis_outcome",
                "asof": "2026-12-11",
                "data": {"rows": [
                    {"stock_code": "600519", "analysis_date": "2026-10-01",
                     "signal": "BUY", "confidence": "高", "verdict": "通过：好",
                     "mos_at_entry": 25.0,
                     "excess_20": 0.05, "excess_60": 0.10, "excess_120": 0.2},
                    {"stock_code": "600519", "analysis_date": "2026-10-01",
                     "signal": "BUY", "confidence": "高", "verdict": "通过：好",
                     "mos_at_entry": 25.0,
                     "excess_20": 0.05, "excess_60": 0.10, "excess_120": 0.2},
                    {"stock_code": "000001", "analysis_date": "2026-10-01",
                     "signal": "BUY", "confidence": "中", "verdict": "通过：好",
                     "mos_at_entry": -5.0,
                     "excess_20": -0.01, "excess_60": 0.02, "excess_120": 0.03},
                    {"stock_code": "000002", "analysis_date": "2026-10-02",
                     "signal": "AVOID", "confidence": "中", "verdict": "不通过：贵",
                     "mos_at_entry": 40.0,
                     "excess_20": -0.03, "excess_60": None, "excess_120": None},
                ]}}

    def screening_detail(self):
        def raw(sig):
            return json.dumps({"signal": sig, "buy_zone": "10-12"})
        return {"available": True, "asof": "2026-12-11",
                "data": {"rows": [
                    {"code": "600519", "ai_trade_strategy": raw("BUY")},
                    {"code": "000001", "ai_trade_strategy": raw("AVOID")},
                    {"code": "000002", "ai_trade_strategy": None,
                     "ai_failed": 1},
                ]}}


def test_scorecard_aggregates_by_signal_and_confidence():
    out = build_value_scorecard(mother=_Mother())
    assert out["available"] is True and out["n"] == 3
    assert out["raw_n"] == 4 and out["duplicates_removed"] == 1
    buys = out["by_signal"]["BUY"]
    assert buys["n"] == 2
    assert buys["excess_20_mean"] == 0.02
    assert buys["win_rate_20"] == 0.5
    assert buys["sufficient_20"] is False
    assert out["by_signal"]["AVOID"]["win_rate_20"] == 0.0
    assert out["by_confidence"]["高"]["n"] == 1
    assert set(out["by_verdict"]) == {"通过", "不通过"}
    assert "25.0" not in out["by_mos"] and out["by_mos"]["20-30"]["n"] == 1
    assert out["by_mos"][">=30"]["n"] == 1
    assert out["latest_signal_shape"]["signals"]["BUY"] == 1
    assert out["latest_signal_shape"]["ai_failed"] == 1
    assert out["latest_signal_shape"]["with_buy_zone"] == 2
    assert out["warnings"]


def test_scorecard_unavailable():
    class _Bad:
        def outcome_samples(self, **kw):
            return {"available": False, "note": "no samples"}
    out = build_value_scorecard(mother=_Bad())
    assert out["available"] is False and "no samples" in out["reason"]
