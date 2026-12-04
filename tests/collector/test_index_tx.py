"""腾讯指数日线兜底单测（2026-12-05）。

背景：东财 `push2his` 连接被重置、新浪 sh000922 停在 11-30 时，腾讯仍有
12-01..12-04。hermetic：fake ak，不联网。
"""

import pandas as pd

from src.collector import akshare_fetcher as f


def test_fetch_index_kline_tx_normalizes_and_slices(monkeypatch):
    class FakeAk:
        @staticmethod
        def stock_zh_index_daily_tx(symbol):
            assert symbol == "sh000922"
            return pd.DataFrame([
                {"date": "2026-12-03", "open": 5463.28, "close": 5457.49,
                 "high": 5487.77, "low": 5447.41, "amount": 46102942.0},
                {"date": "2026-12-04", "open": 5463.36, "close": 5432.61,
                 "high": 5463.98, "low": 5409.72, "amount": 61911583.0},
                # 无收盘价的行剔除，不填 0
                {"date": "2026-12-05", "open": 5432.61, "close": None,
                 "high": 5432.61, "low": 5432.61, "amount": 0.0},
            ])

    monkeypatch.setattr(f, "ak", FakeAk)
    rows = f.fetch_index_kline_tx("sh000922", limit=1)
    assert [r["trade_date"] for r in rows] == ["2026-12-04"]
    assert rows[0]["close"] == 5432.61
    # 腾讯只有 amount，没有 volume；volume 记 0，不伪造成交量
    assert rows[0]["volume"] == 0
    assert rows[0]["amount"] == 61911583.0


def test_fetch_index_kline_tx_empty_on_error(monkeypatch):
    class Broken:
        @staticmethod
        def stock_zh_index_daily_tx(symbol):
            raise RuntimeError("network down")

    monkeypatch.setattr(f, "ak", Broken)
    assert f.fetch_index_kline_tx("sh000922") == []
