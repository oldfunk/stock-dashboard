"""K 线 volume 单位契约（2026-12-06）：库内是“股”，不是“手”。

生产实测 `amount / volume ≈ close`（002843 15.76≈16.24），所以新浪 volume
可直接写入，不做 /100；禁止把股写成手。
"""
from src.collector.price_model import merge_price_model


def test_merge_price_model_preserves_share_volume():
    raw = [{"trade_date": "2026-12-04", "open": 10.0, "close": 10.0,
            "high": 10.0, "low": 10.0, "volume": 1000.0,
            "amount": 10000.0, "turnover": 1.0}]
    adj = [{"trade_date": "2026-12-04", "open": 100.0, "close": 100.0,
            "high": 100.0, "low": 100.0}]
    rows = merge_price_model(raw, adj)
    assert rows[0]["volume"] == 1000.0
    assert rows[0]["amount"] / rows[0]["volume"] == 10.0
