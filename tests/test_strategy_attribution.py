"""G3-1a 按策略归因（只读，当前归属近似）单测。"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from paper_trading.broker.paper_broker import PaperBroker  # noqa: E402
from paper_trading.models import Order, OrderType, TradingConfig  # noqa: E402
from paper_trading.strategy.attribution import (  # noqa: E402
    attribution_by_strategy, symbol_strategy_map)


def _db(tmp_path):
    p = tmp_path / "acct.db"
    c = sqlite3.connect(p)
    c.execute("CREATE TABLE strategy_alloc_pos (symbol TEXT PRIMARY KEY,"
              " strategy TEXT NOT NULL, updated_at TEXT)")
    c.execute("INSERT INTO strategy_alloc_pos VALUES ('600519','ma_cross','x')")
    c.commit()
    c.close()
    return p


def test_order_and_fill_persist_strategy(tmp_path):
    b = PaperBroker(tmp_path / "a.db",
                    TradingConfig(initial_cash=100000.0))
    o = b.submit_order(Order(symbol="600519", direction=1, volume=100,
                             order_type=OrderType.LIMIT, limit_price=10.0,
                             prev_close=10.0, ref_high=10.5, ref_low=9.5,
                             strategy="ma_cross"))
    assert o.status.value == "filled"
    import sqlite3
    c = sqlite3.connect(b.db_path)
    try:
        assert c.execute("select strategy from orders where order_id=?",
                         (o.order_id,)).fetchone()[0] == "ma_cross"
        assert c.execute("select strategy from fills where order_id=?",
                         (o.order_id,)).fetchone()[0] == "ma_cross"
    finally:
        c.close()


def test_fill_strategy_wins_over_current_mapping(tmp_path):
    fills = [{"symbol": "600519", "direction": 1, "volume": 100,
              "price": 10.0, "strategy": "rsi_zone"}]
    out = attribution_by_strategy(fills, [], {"600519": "ma_cross"})
    assert out["items"][0]["strategy"] == "rsi_zone"


def test_symbol_map_and_grouping(tmp_path):
    db = _db(tmp_path)
    assert symbol_strategy_map(db) == {"600519": "ma_cross"}
    fills = [
        {"symbol": "600519", "direction": 1, "volume": 100, "price": 10.0,
         "commission": 5.0, "stamp_duty": 0.0, "transfer_fee": 0.0},
        {"symbol": "600519", "direction": -1, "volume": 50, "price": 12.0,
         "commission": 5.0, "stamp_duty": 0.6, "transfer_fee": 0.0},
        {"symbol": "000001", "direction": 1, "volume": 100, "price": 5.0,
         "commission": 5.0, "stamp_duty": 0.0, "transfer_fee": 0.0},
    ]
    positions = [
        {"symbol": "600519", "total_volume": 50, "avg_cost": 10.0,
         "current_price": 13.0, "market_value": 650.0},
    ]
    out = attribution_by_strategy(fills, positions, {"600519": "ma_cross"})
    items = {x["strategy"]: x for x in out["items"]}
    m = items["ma_cross"]
    assert m["buy_amount"] == 1000.0
    assert m["sell_amount"] == 600.0
    assert m["fees"] == 10.6
    assert m["net_cash"] == round(600 - 1000 - 10.6, 2)
    assert m["positions"] == 1 and m["unrealized_pnl"] == 150.0
    assert items["unassigned"]["buy_amount"] == 500.0
    assert out["unassigned"]["strategy"] == "unassigned"
