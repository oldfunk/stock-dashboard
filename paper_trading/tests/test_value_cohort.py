"""价值 cohort：T+1 前向收益 + 同日横截面 spread（只读）。"""
from __future__ import annotations

from paper_trading.strategy.value_cohort import build_value_cohort


class _Mother:
    def outcome_samples(self, *, benchmark="sh000300", since=None):
        return {"available": True, "source": "mother:analysis_outcome",
                "asof": "2026-01-01",
                "data": {"rows": [
                    {"stock_code": "600519", "analysis_date": "2026-01-01",
                     "signal": "BUY"},
                    {"stock_code": "000001", "analysis_date": "2026-01-01",
                     "signal": "AVOID"},
                    {"stock_code": "600519", "analysis_date": "2026-01-01",
                     "signal": "BUY"},     # 重复，应去重
                ]}}

    def price_panel(self, codes, start, end):
        def bars(opens, closes):
            return [{"date": f"2026-01-0{i+1}", "open": opens[i],
                     "close": closes[i]} for i in range(len(opens))]
        return {"available": True, "source": "mother:kline_daily",
                "data": {
                    "600519": bars([9, 10, 10, 12], [9, 10, 10, 12]),
                    "000001": bars([20, 20, 20, 22], [20, 20, 20, 22]),
                }}

    def benchmark_bars(self, code="sh000300", start="", end=""):
        return {"available": True, "source": "mother:benchmark_daily",
                "data": [{"date": f"2026-01-0{i+1}", "close": [100, 100, 100, 101][i]}
                         for i in range(4)]}


def test_value_gate_classification():
    from paper_trading.strategy.value_cohort import classify_value_cohort

    def cohort(m60, n60, w60, m90, n90):
        return {"available": True, "asof": "2026-12-11",
                "cross_section": {
                    "60": {"buy_minus_all": {"n_dates": n60,
                                             "mean_pp": m60, "win": w60}},
                    "90": {"buy_minus_all": {"n_dates": n90,
                                             "mean_pp": m90, "win": None}},
                }}
    assert classify_value_cohort(cohort(-0.04, 7, 0.43, -4.71, 7))["decision"] == "reject"
    assert classify_value_cohort(cohort(3.0, 8, 0.6, -1.0, 7))["decision"] == "watch"
    assert classify_value_cohort(cohort(3.0, 8, 0.6, 1.0, 7))["decision"] == "candidate"
    assert classify_value_cohort(cohort(1.0, 3, 0.5, 0.5, 3))["decision"] == "insufficient"
    out = build_value_cohort(mother=_Mother(), horizons=(2, 120))
    assert out["available"] is True
    assert out["n"] == 2                      # 去重后 BUY + AVOID
    buy = out["by_signal"]["BUY"]["2"]
    assert buy["n"] == 1
    assert buy["mean_pp"] == 19.0             # 20% - 1% = 19pp
    avoid = out["by_signal"]["AVOID"]["2"]
    assert avoid["n"] == 1
    assert avoid["mean_pp"] == 9.0            # 10% - 1% = 9pp
    cross = out["cross_section"]["2"]
    assert cross["buy_minus_all"]["mean_pp"] == 5.0   # 20% - (20+10)/2
    assert cross["buy_minus_avoid"]["mean_pp"] == 10.0
    assert out["coverage"]["120"] == 0
    assert any("120" in w for w in out["warnings"])
