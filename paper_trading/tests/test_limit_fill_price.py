"""限价单成交价不得越过限价（:8081 6.68→6.69 / 22.90→22.89 / 49.30→49.29 复盘）。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from paper_trading.broker.paper_broker import PaperBroker  # noqa: E402
from paper_trading.models import Order, OrderStatus, OrderType, TradingConfig  # noqa: E402


def _order(sym, direction, volume, price):
    return Order(symbol=sym, direction=direction, volume=volume,
                 order_type=OrderType.LIMIT, limit_price=price)


def test_buy_limit_fills_at_or_below_limit(tmp_path):
    b = PaperBroker(tmp_path / "a.db",
                    TradingConfig(initial_cash=100000, slippage_fixed=0.01))
    o = b.submit_order(_order("002215", 1, 100, 6.68))
    assert o.status == OrderStatus.FILLED
    assert o.filled_price == 6.68          # 旧实现会填 6.69


def test_sell_limit_fills_at_or_above_limit(tmp_path):
    b = PaperBroker(tmp_path / "a.db",
                    TradingConfig(initial_cash=100000, slippage_fixed=0.01))
    # 直接验证成交价函数（同日买入 T+1 不可卖；限价方向与滑点无关）
    assert b._fill_price(_order("002215", -1, 100, 22.90)) == 22.90
    assert b._fill_price(_order("002215", 1, 100, 22.90)) == 22.90
