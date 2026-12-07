"""G2-3a 影子统计（只读）单测。"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from paper_trading.broker.paper_broker import PaperBroker  # noqa: E402
from paper_trading.models import Order, OrderType, TradingConfig  # noqa: E402
from paper_trading.utils.shadow_report import summarize  # noqa: E402

TODAY = date.today().isoformat()


def _broker(tmp_path):
    return PaperBroker(tmp_path / "acct.db",
                       TradingConfig(initial_cash=1_000_000.0,
                                     max_volume_participation=0.0,
                                     max_volume_participation_shadow=0.05))


def test_shadow_summary_aggregates_and_counts_buy_orders(tmp_path):
    b = _broker(tmp_path)
    b.submit_order(Order(symbol="600519", direction=1, volume=100,
                         order_type=OrderType.LIMIT, limit_price=10.0,
                         prev_close=10.0, ref_high=10.5, ref_low=9.5,
                         ref_volume=100000, ref_close=10.0))
    b.log_operation("matching:shadow",
                    {"symbol": "600519", "volume": 6000, "ref_volume": 100000,
                     "rate": 0.05, "allowed": 5000, "source": "rqalpha-agent"},
                    True, {"would_reject": True,
                           "reason": "超当日成交量比例：委托 6000 > 5000"})
    b.log_operation("matching:shadow",
                    {"symbol": "000001", "volume": 2000, "ref_volume": 10000,
                     "rate": 0.05, "allowed": 500, "source": "rqalpha-rule"},
                    True, {"would_reject": True,
                           "reason": "超当日成交量比例：委托 2000 > 500"})
    out = summarize(b.db_path, days=7, today=TODAY)
    assert out["total"] == 2
    assert out["buy_orders"] == 1
    assert out["share_of_buy_attempts"] == round(2 / 3, 6)
    assert {x["key"] for x in out["by_symbol"]} == {"600519", "000001"}
    assert {x["key"] for x in out["by_source"]} == {"rqalpha-agent",
                                                    "rqalpha-rule"}
    assert out["by_reason"][0]["key"] == "超当日成交量比例"
    assert out["by_reason"][0]["n"] == 2


def test_shadow_summary_empty_window(tmp_path):
    b = _broker(tmp_path)
    out = summarize(b.db_path, days=7, today=TODAY)
    assert out["ok"] and out["total"] == 0
    assert out["by_symbol"] == [] and out["latest"] is None
