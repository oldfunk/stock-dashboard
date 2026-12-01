"""P1 parity 前置：日内报单上限必须按日重置（2026-12-01 发现）。"""
from datetime import datetime

from paper_trading.engine.backtest import Backtester, FeeModel
from paper_trading.models import Bar


def _bars(sym, days, price=10.0):
    return [Bar(symbol=sym, timestamp=datetime.fromisoformat(d), open=price,
                high=price * 1.01, low=price * 0.99, close=price, volume=1000)
            for d in days]


def test_daily_order_cap_resets_each_day():
    days = ["2026-03-02", "2026-03-03", "2026-03-04", "2026-03-05",
            "2026-03-06"]
    cfg = {
        "min_ticket_cny": 0,
        "max_orders_per_day": 1,
        "max_turnover_per_day": 0,
        "rules": [{
            "id": "buy", "type": "price_level", "symbol": "A",
            "params": {"op": "below", "value": 11},
            "action": {"side": "buy", "value": 10000}, "once": False,
        }],
    }
    res = Backtester(cfg, fee=FeeModel()).run(
        {"A": _bars("A", days)}, days, initial_cash=100000)
    buys = [t for t in res.trades if t["side"] == "buy"]
    # 每天最多 1 笔：信号日 3-03/3-04/3-05 → 3 笔；旧实现累计只允许 1 笔
    assert len(buys) == 3, res.trades


def test_rq_backtest_slippage_config_is_pure():
    from paper_trading.engine.rq_backtest import RqBacktester

    a = RqBacktester({"rules": []}, slippage_fixed=0.01, slippage_pct=0.0)
    assert a._slippage_config() == ("TickSizeSlippage", 1.0)
    b = RqBacktester({"rules": []}, slippage_fixed=0.0, slippage_pct=0.001)
    assert b._slippage_config() == ("PriceRatioSlippage", 0.001)
    assert a._exec_price(10.0, "buy") == 10.01
    assert a._exec_price(10.0, "sell") == 9.99
