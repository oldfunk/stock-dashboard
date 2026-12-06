"""北交所日线新浪兜底（2026-12-05）。

历史审计把 Sina 北交所整体判为不支持（批13-d，依据 920305 的 JSONDecodeError）；
2026-12-05 生产实测 920156/920000 等 920 号段有日线，只有停牌/无数据的
920305 报错。这里锁定：东财失败后 BJ 走新浪双拉，单只失败返回 []。
"""
import pandas as pd

from src.collector import akshare_fetcher as f


def _df(adjust):
    base = 30.0 if adjust == "" else 300.0
    return pd.DataFrame([
        {"date": "2026-12-03", "open": base, "close": base,
         "high": base, "low": base, "volume": 100, "amount": 200,
         "outstanding_share": 300},
        {"date": "2026-12-04", "open": base, "close": base,
         "high": base, "low": base, "volume": 100, "amount": 200,
         "outstanding_share": 300},
    ])


def test_bj_qfq_falls_back_to_sina_three_columns(monkeypatch):
    seen = []

    class FakeAk:
        @staticmethod
        def stock_zh_a_daily(symbol, start_date, end_date, adjust):
            assert symbol == "bj920156"
            seen.append(adjust)
            return _df(adjust)

    monkeypatch.setattr(f, "ak", FakeAk)
    monkeypatch.setattr(f, "_fetch_kline_full_model_em", lambda *a, **k: [])
    rows = f.fetch_kline_data("920156", start_date="2026-12-01",
                              adjust="qfq")
    assert seen == ["", "hfq"]
    assert [r["trade_date"] for r in rows] == ["2026-12-03", "2026-12-04"]
    # 三列模型：raw=30, adj=300, 展示价按最新交集缩放回 30
    assert rows[-1]["close"] == 30.0
    assert rows[-1]["close_raw"] == 30.0
    assert rows[-1]["close_adj"] == 300.0
    # 新浪 volume 与库内同为“股”，直接保留（2026-12-06 实测 amount/volume≈close）
    assert rows[-1]["volume"] == 100


def test_bj_non_qfq_uses_sina_single_pull(monkeypatch):
    seen = []

    class FakeAk:
        @staticmethod
        def stock_zh_a_daily(symbol, start_date, end_date, adjust):
            seen.append(adjust)
            return _df(adjust)

    monkeypatch.setattr(f, "ak", FakeAk)
    monkeypatch.setattr(f, "_fetch_kline_em", lambda *a, **k: [])
    rows = f.fetch_kline_data("920156", start_date="2026-12-01", adjust="")
    assert seen == [""]
    assert rows[-1]["close"] == 30.0


def test_bj_sina_error_returns_empty_not_unsupported(monkeypatch):
    class Broken:
        @staticmethod
        def stock_zh_a_daily(symbol, start_date, end_date, adjust):
            raise RuntimeError("No value to decode")

    monkeypatch.setattr(f, "ak", Broken)
    monkeypatch.setattr(f, "_fetch_kline_full_model_em", lambda *a, **k: [])
    assert f.fetch_kline_data("920305", start_date="2026-12-01",
                              adjust="qfq") == []
