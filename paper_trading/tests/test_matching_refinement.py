"""撮合细化 v1 单测：成交量参与率 + 一字板/涨跌停排队近似（默认关闭）。"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from paper_trading.broker.paper_broker import PaperBroker  # noqa: E402
from paper_trading.engine.backtest import Backtester  # noqa: E402
from paper_trading.engine.matching import (  # noqa: E402
    check_buy_volume, limit_pct_for, locked_limit_reason, shadow_buy_volume,
    validate_rate,
)
from paper_trading.models import Bar, Order, OrderStatus, OrderType, TradingConfig  # noqa: E402


def _order(sym="600519", direction=1, volume=100, price=10.0, **kw) -> Order:
    return Order(symbol=sym, direction=direction, volume=volume,
                 order_type=OrderType.LIMIT, limit_price=price, **kw)


# ---------------- 纯函数 ----------------

def test_validate_rate_bounds():
    assert validate_rate(0) == 0.0
    assert validate_rate("0.05") == 0.05
    for bad in (-0.1, 1.0, 1.5, "x"):
        with pytest.raises(ValueError):
            validate_rate(bad)


def test_limit_pct_for_boards():
    assert limit_pct_for("600519") == 0.10
    assert limit_pct_for("300750") == 0.20
    assert limit_pct_for("688981") == 0.20
    assert limit_pct_for("830799") == 0.30
    assert limit_pct_for("430047") == 0.30


def test_volume_cap_pass_reject_missing_and_disabled():
    assert check_buy_volume(100, 1000, 0.1) is None          # 100 <= floor(1000*0.1)
    assert "超当日成交量" in check_buy_volume(200, 1000, 0.1)
    assert "无当日成交量" in check_buy_volume(100, None, 0.1)
    assert "无当日成交量" in check_buy_volume(100, 0, 0.1)
    assert check_buy_volume(10 ** 9, 1000, 0.0) is None      # rate=0 关闭


def test_shadow_volume_matches_real_rule_but_does_not_reject():
    # 影子口径与正式闸门完全一致：正式会拒 ⇒ 影子记录
    rec = shadow_buy_volume(6000, 100000, 0.05)      # 上限 5000 股
    assert rec and rec["would_reject"] is True
    assert rec["allowed"] == 5000 and rec["volume"] == 6000
    # 正式会过 ⇒ 影子不记录
    assert shadow_buy_volume(5000, 100000, 0.05) is None
    # 缺量 fail-closed，同样进影子
    missing = shadow_buy_volume(100, None, 0.05)
    assert missing and "无当日成交量" in missing["reason"]
    # 影子率 0 = 关闭
    assert shadow_buy_volume(10 ** 9, 1000, 0.0) is None


def test_validate_rate_shadow_name_in_error():
    with pytest.raises(ValueError, match="max_volume_participation_shadow"):
        validate_rate(1.2, name="max_volume_participation_shadow")


def test_locked_limit_buy_sell_and_non_locked():
    # 10 元主板：涨停 11.00；收盘仍在涨停 ⇒ 拒买
    assert "涨停" in locked_limit_reason(1, 11.0, 11.0, 10.0, "600519")
    # 收盘回落 10.50 ⇒ 非一字，需靠其它闸门
    assert locked_limit_reason(1, 11.0, 10.5, 10.0, "600519") is None
    # 跌停 9.00；收盘仍在跌停 ⇒ 拒卖
    assert "跌停" in locked_limit_reason(-1, 9.0, 9.0, 10.0, "600519")
    assert locked_limit_reason(-1, 9.0, 9.5, 10.0, "600519") is None
    # 缺参考价不误判
    assert locked_limit_reason(1, 11.0, None, 10.0, "600519") is None


# ---------------- PaperBroker 接线 ----------------

def _broker(tmp_path, rate=0.1, shadow=0.0):
    return PaperBroker(tmp_path / "acct.db",
                       TradingConfig(initial_cash=1_000_000.0,
                                     max_volume_participation=rate,
                                     max_volume_participation_shadow=shadow))


def _buy(broker, volume, ref_volume=1000, price=10.0, **kw):
    return broker.submit_order(_order(
        volume=volume, price=price, prev_close=10.0,
        ref_high=price + 0.5, ref_low=price - 0.5,
        ref_volume=ref_volume, ref_close=price, **kw))


def test_broker_volume_cap_rejects_and_passes(tmp_path):
    b = _broker(tmp_path, 0.1)
    ok = _buy(b, 100, ref_volume=1000)       # 上限 100 股
    assert ok.status == OrderStatus.FILLED
    bad = _buy(b, 200, ref_volume=1000)
    assert bad.status == OrderStatus.REJECTED
    assert "成交量" in (bad.reason or "")


def test_broker_missing_ref_volume_fail_closed(tmp_path):
    b = _broker(tmp_path, 0.1)
    r = _buy(b, 100, ref_volume=None)
    assert r.status == OrderStatus.REJECTED
    assert "无当日成交量" in (r.reason or "")


def test_broker_sell_not_blocked_by_volume_cap(tmp_path):
    b = _broker(tmp_path, 0.1)
    # 卖出只受持仓/跌停约束；这里没有持仓，拒因应是“可卖”而不是“成交量”
    r = b.submit_order(_order(direction=-1, volume=1000, price=9.5,
                              prev_close=10.0, ref_high=10.0, ref_low=9.0,
                              ref_volume=100, ref_close=9.5))
    assert r.status == OrderStatus.REJECTED
    assert "成交量" not in (r.reason or "")


def test_broker_locked_limit_buy_and_sell(tmp_path):
    b = _broker(tmp_path, 0.0)
    buy = _buy(b, 100, ref_volume=100000, price=11.0)
    buy.prev_close = 10.0
    buy.ref_close = 11.0
    r = b.submit_order(buy)
    assert r.status == OrderStatus.REJECTED and "涨停" in (r.reason or "")
    sell = _order(direction=-1, volume=100, price=9.0, prev_close=10.0,
                  ref_high=10.0, ref_low=9.0, ref_close=9.0)
    rs = b.submit_order(sell)
    assert rs.status == OrderStatus.REJECTED and "跌停" in (rs.reason or "")


def test_broker_rate_zero_preserves_full_fill(tmp_path):
    b = _broker(tmp_path, 0.0)
    r = _buy(b, 1000, ref_volume=100)
    assert r.status == OrderStatus.FILLED


def test_broker_shadow_logs_would_reject_but_still_fills(tmp_path):
    b = _broker(tmp_path, rate=0.0, shadow=0.05)
    r = _buy(b, 6000, ref_volume=100000)     # 正式率 0 → 照常成交
    assert r.status == OrderStatus.FILLED
    assert b.has_op_with("matching:shadow", "600519"), b.get_op_log(20)
    # 真实订单/成交不受影响
    assert r.filled_volume == 6000


def test_broker_shadow_no_record_when_would_pass(tmp_path):
    b = _broker(tmp_path, rate=0.0, shadow=0.05)
    r = _buy(b, 100, ref_volume=100000)      # 100 <= 5000，不该有影子
    assert r.status == OrderStatus.FILLED
    assert not b.has_op_with("matching:shadow", "600519")


def test_broker_public_shadow_hook_for_rqalpha_paths(tmp_path):
    b = _broker(tmp_path, rate=0.0, shadow=0.05)
    rec = b.log_matching_shadow(symbol="000001", volume=6000,
                                ref_volume=100000, source="rqalpha-agent")
    assert rec and rec["would_reject"] is True
    assert b.has_op_with("matching:shadow", "rqalpha-agent")
    # 显式 rate=0 时不记录（测试/研究可临时关闭）
    assert b.log_matching_shadow(symbol="000001", volume=6000,
                                 ref_volume=100000,
                                 source="rqalpha-agent", rate=0.0) is None


def test_broker_shadow_zero_keeps_oplog_clean(tmp_path):
    b = _broker(tmp_path, rate=0.0, shadow=0.0)
    r = _buy(b, 6000, ref_volume=100000)
    assert r.status == OrderStatus.FILLED
    assert not b.has_op_with("matching:shadow", "600519")


# ---------------- 回测接线 ----------------

def _bars(sym="600519", volumes=(1000, 1000, 1000)):
    base = datetime(2026, 1, 5)
    out = []
    for i, v in enumerate(volumes):
        px = 9.0
        out.append(Bar(symbol=sym, timestamp=base + timedelta(days=i),
                       open=px, high=px + 0.2, low=px - 0.2, close=px,
                       volume=v, amount=px * v))
    return out


def _cfg():
    return {"enabled": False, "universe": "list", "min_ticket_cny": 0.0,
            "max_orders_per_day": 10, "max_turnover_per_day": 0,
            "rules": [{"id": "buy-low", "type": "price_level",
                       "symbols": ["600519"],
                       "params": {"op": "below", "value": 10.0},
                       "action": {"side": "buy", "value": 20000.0},
                       "once": False}]}


def _run(rate, shadow=0.0):
    days = ["2026-01-05", "2026-01-06", "2026-01-07"]
    bt = Backtester(_cfg(), max_volume_participation=rate,
                    max_volume_participation_shadow=shadow, risk={})
    return bt.run({"600519": _bars()}, days, initial_cash=100000.0)


def test_backtest_volume_cap_skips_buy():
    res = _run(0.1)       # 2000 股 > 1000*10%=100 股
    assert res.trades == []
    assert any("超当日成交量" in s.get("why", "") for s in res.skipped), res.skipped


def test_backtest_rate_zero_keeps_full_fill():
    res = _run(0.0)
    assert len(res.trades) == 1
    assert res.trades[0]["volume"] == 2200


def test_backtest_missing_volume_fail_closed():
    bt = Backtester(_cfg(), max_volume_participation=0.1, risk={})
    cash, tr, skip = bt._buy(100000.0, "600519", 20000.0, 9.0,
                             "2026-01-06", ref_volume=0)
    assert tr is None
    assert "无当日成交量" in (skip or {}).get("why", "")


def test_backtest_shadow_records_without_blocking():
    res = _run(0.0, shadow=0.05)     # 2200 股 > 1000*5%=50 股
    assert len(res.trades) == 1      # 不实际拒
    assert res.shadow and res.shadow[0]["symbol"] == "600519"
    assert res.shadow[0]["would_reject"] is True
    assert not any("超当日成交量" in s.get("why", "") for s in res.skipped)


def test_backtest_shadow_zero_keeps_old_output():
    res = _run(0.0, shadow=0.0)
    assert len(res.trades) == 1
    assert res.shadow == []


def test_backtest_real_reject_not_double_counted_as_shadow():
    res = _run(0.1, shadow=0.05)     # 正式率已拒 ⇒ 不再记影子
    assert res.trades == []
    assert res.shadow == []
