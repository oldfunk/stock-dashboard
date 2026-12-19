"""Phase L2：rqalpha 账户快照投影账本 + 写入前对账（2026-12-19）。"""
from __future__ import annotations

import sqlite3
from datetime import date
from types import SimpleNamespace

import pytest

from paper_trading.broker.paper_broker import PaperBroker
from paper_trading.integration.rq_engine import ledger as ld
from paper_trading.integration.rq_engine.account_snapshot import (
    stock_account_snapshot,
)
from paper_trading.models import TradingConfig

CASH = 100_000.0
TODAY = date.today().isoformat()


@pytest.fixture()
def broker(tmp_path):
    return PaperBroker(db_path=str(tmp_path / "acct.db"),
                       config=TradingConfig(initial_cash=CASH))


def mktrade(symbol="000651.XSHE", side="buy", volume=1000, price=37.58,
            commission=9.395, tax=0.0, other_fees=0.3758):
    return {"symbol": symbol, "side": side, "volume": volume, "price": price,
            "commission": commission, "tax": tax, "other_fees": other_fees,
            "cost": round(commission + tax + other_fees, 4)}


def _rows(broker, table):
    with sqlite3.connect(str(broker.db_path)) as c:
        c.row_factory = sqlite3.Row
        return [dict(r) for r in c.execute(f"SELECT * FROM {table}").fetchall()]  # noqa: S608


def _snap_for_buy():
    exp_cash = CASH - 1000 * 37.58 - 9.395 - 0.3758
    return {
        "asof_event": "POST_SETTLEMENT", "date": TODAY,
        "cash": round(exp_cash, 4), "frozen_cash": 0.0,
        "total_value": round(exp_cash + 1000 * 38.0, 4),
        "market_value": 38000.0,
        "positions": {"000651.XSHE": {
            "quantity": 1000, "closable": 0,
            "avg_price": 37.58, "last_price": 38.0}},
    }


def test_post_session_projects_framework_snapshot_cash_positions_t1(broker):
    trade = mktrade()
    snap = _snap_for_buy()
    res = ld.post_session(broker, {"trades": [trade], "account_snapshot": snap},
                          today=TODAY, fp="fp-snap")
    assert res["ok"] is True and res["snapshot"]["ok"] is True
    assert broker.get_cash() == pytest.approx(snap["cash"])
    pos = broker.get_position("000651")
    assert pos is not None
    assert (pos.total_volume, pos.available_volume) == (1000, 0)
    # 成本元数据仍由成交审计维护（含费成本；不是用 snapshot.avg_price 覆盖）
    assert pos.avg_cost == pytest.approx((1000 * 37.58 + 9.395 + 0.3758) / 1000)
    assert pos.entry_day == TODAY
    fz = _rows(broker, "t1_freeze")
    assert len(fz) == 1 and fz[0]["volume"] == 1000 and fz[0]["is_unfrozen"] == 0
    assert 1 == len(_rows(broker, "fills"))

    # 同一 evidence 重放：审计幂等，快照投影也幂等
    res2 = ld.post_session(broker, {"trades": [trade], "account_snapshot": snap},
                           today=TODAY, fp="fp-snap")
    assert res2["ok"] is True
    assert res2["posted"] == [] and len(res2["skipped"]) == 1
    assert broker.get_cash() == pytest.approx(snap["cash"])
    assert len(_rows(broker, "fills")) == 1
    assert len(_rows(broker, "t1_freeze")) == 1


def test_snapshot_projection_releases_t1_when_framework_closable(broker):
    trade = mktrade()
    snap = _snap_for_buy()
    assert ld.post_session(broker, {"trades": [trade], "account_snapshot": snap},
                           today=TODAY, fp="fp-d1")["ok"]
    snap2 = {**snap, "positions": {"000651.XSHE": {
        **snap["positions"]["000651.XSHE"], "closable": 1000}}}
    res = ld.post_session(broker, {"trades": [], "account_snapshot": snap2},
                          today="2099-01-01", fp="fp-d2")
    assert res["ok"] is True
    pos = broker.get_position("000651")
    assert (pos.total_volume, pos.available_volume) == (1000, 1000)
    fz = _rows(broker, "t1_freeze")
    assert len(fz) == 1 and fz[0]["is_unfrozen"] == 1


def test_post_session_rejects_snapshot_cash_mismatch_before_writing(broker):
    trade = mktrade()
    snap = _snap_for_buy()
    snap["cash"] = round(snap["cash"] + 10.0, 4)
    res = ld.post_session(broker, {"trades": [trade], "account_snapshot": snap},
                          today=TODAY, fp="fp-bad")
    assert res["ok"] is False
    assert res["errors"][0]["why"] == "snapshot_cash_mismatch"
    assert broker.get_cash() == pytest.approx(CASH)
    assert _rows(broker, "orders") == [] and _rows(broker, "fills") == []
    assert _rows(broker, "positions") == []


def test_post_session_rejects_snapshot_positions_mismatch_before_writing(broker):
    trade = mktrade()
    snap = _snap_for_buy()
    snap["positions"]["000651.XSHE"]["quantity"] = 200
    res = ld.post_session(broker, {"trades": [trade], "account_snapshot": snap},
                          today=TODAY, fp="fp-badq")
    assert res["ok"] is False
    assert res["errors"][0]["why"] == "snapshot_positions_mismatch"
    assert _rows(broker, "fills") == [] and broker.get_cash() == pytest.approx(CASH)


def test_post_session_require_snapshot_fails_closed(broker):
    trade = mktrade()
    res = ld.post_session(broker, {"trades": [trade]}, today=TODAY,
                          fp="fp-missing", require_snapshot=True)
    assert res["ok"] is False
    assert res["errors"][0]["why"] == "snapshot_missing"
    assert _rows(broker, "fills") == [] and broker.get_cash() == pytest.approx(CASH)


def test_post_session_invalid_snapshot_error_field_fails_closed(broker):
    trade = mktrade()
    res = ld.post_session(
        broker, {"trades": [trade], "account_snapshot": {"error": "采集失败"}},
        today=TODAY, fp="fp-invalid", require_snapshot=True)
    assert res["ok"] is False
    assert res["errors"][0]["why"] == "snapshot_invalid"
    assert _rows(broker, "fills") == [] and broker.get_cash() == pytest.approx(CASH)


def test_snapshot_projection_preserves_cost_metadata_for_existing_position(broker):
    # 先建仓（通过快照路径），再给一张只改数量/可卖/现金的快照
    snap = _snap_for_buy()
    assert ld.post_session(broker, {"trades": [mktrade()],
                                    "account_snapshot": snap},
                           today=TODAY, fp="fp-meta")["ok"]
    before = broker.get_position("000651")
    # 当日再买 500，快照 avg_price 是框架口径（不覆盖我们的含费成本）
    t2 = mktrade(volume=500, price=38.0, commission=5.0, other_fees=0.19)
    cash2 = round(snap["cash"] - 500 * 38.0 - 5.0 - 0.19, 4)
    snap2 = {**snap, "cash": cash2,
             "total_value": round(cash2 + 1500 * 38.0, 4),
             "positions": {"000651.XSHE": {
                 "quantity": 1500, "closable": 0,
                 "avg_price": 37.9, "last_price": 38.0}}}
    res = ld.post_session(broker, {"trades": [t2], "account_snapshot": snap2},
                          today=TODAY, fp="fp-meta2")
    assert res["ok"] is True
    p = broker.get_position("000651")
    assert (p.total_volume, p.available_volume) == (1500, 0)
    exp_avg = (before.avg_cost * 1000 + 500 * 38.0 + 5.0 + 0.19) / 1500
    assert p.avg_cost == pytest.approx(exp_avg)
    assert p.entry_day == before.entry_day


def test_stock_account_snapshot_helper_reads_framework_object():
    pos = SimpleNamespace(quantity=1000, closable=0, avg_price=37.58,
                          last_price=38.0)
    acct = SimpleNamespace(cash=62410.2292, frozen_cash=0.0,
                           total_value=100410.2292,
                           _positions={"000651.XSHE": {1: pos}})
    env = SimpleNamespace(portfolio=SimpleNamespace(stock_account=acct))
    snap = stock_account_snapshot(env, today="2026-12-18", long_key=1)
    assert snap["cash"] == pytest.approx(62410.2292)
    assert snap["total_value"] == pytest.approx(100410.2292)
    p = snap["positions"]["000651.XSHE"]
    assert p == {"quantity": 1000, "closable": 0,
                 "avg_price": 37.58, "last_price": 38.0}
    with pytest.raises(RuntimeError, match="账户缺失"):
        stock_account_snapshot(SimpleNamespace(portfolio=None), long_key=1)


def test_ledger_init_state_excludes_due_t1_rows_when_today_given(broker):
    from paper_trading.integration.rq_engine.runner import ledger_init_state

    # 造一笔当日买入：available=0，t1_freeze 解冻日为 next_trading_day（TODAY+）
    broker.apply_external_fill(symbol="000651", direction=1, volume=1000,
                               price=37.58, commission=9.395, transfer_fee=0.3758)
    st_plain = ledger_init_state(str(broker.db_path))
    assert st_plain["frozen"] == {"000651.XSHE": 1000}
    # 到了解冻日（unfreeze_date <= 传入 today）：有效冻结应剔除，不能重新注入冻结
    fz = _rows(broker, "t1_freeze")[0]
    st_due = ledger_init_state(str(broker.db_path), today=fz["unfreeze_date"])
    assert st_due["positions"] == {"000651.XSHE": 1000}
    assert st_due["frozen"] == {}


def test_record_close_nav_after_snapshot_projection_matches_snapshot_total(broker):
    """L2-E：NAV 的现金/持仓数量来自快照投影后的账本，总资产与框架快照一致。"""
    snap = _snap_for_buy()
    assert ld.post_session(broker, {"trades": [mktrade()],
                                    "account_snapshot": snap},
                           today=TODAY, fp="fp-nav")["ok"]
    # 造同目录 data.db：raw 当日行存在（record_close_nav 的定稿价闸门）
    with sqlite3.connect(str(broker.db_path.parent / "data.db")) as c:
        c.execute("CREATE TABLE daily_bars_raw (symbol TEXT, timestamp TEXT,"
                  " close REAL)")
        c.execute("INSERT INTO daily_bars_raw VALUES (?,?,?)",
                  ("000651", f"{TODAY}T00:00:00", 38.0))
    out = ld.record_close_nav(broker, {"000651": 38.0}, today=TODAY, fp="fp-nav")
    assert out["recorded"] is True
    assert out["total_value"] == pytest.approx(snap["total_value"], abs=0.01)
    assert out["cash"] == pytest.approx(snap["cash"], abs=0.01)
    assert out["market_value"] == pytest.approx(38000.0, abs=0.01)


def test_cross_day_unfreeze_then_fresh_state_rebuild(broker):
    """L2-D：跨日解冻 + 状态目录丢失后从账本重建，可卖量不再被重新冻结。"""
    from paper_trading.integration.rq_engine.runner import ledger_init_state

    snap = _snap_for_buy()
    assert ld.post_session(broker, {"trades": [mktrade()],
                                    "account_snapshot": snap},
                           today=TODAY, fp="fp-d1")["ok"]
    fz = _rows(broker, "t1_freeze")[0]
    next_day = fz["unfreeze_date"]
    # 下一交易日 rq tick 开头先按业务日释放到期冻结（写回账本）
    assert broker.unfreeze_t1(next_day) == 1
    # 状态重建（模拟 state 丢失：全新读账本得到期初三件套）
    st = ledger_init_state(str(broker.db_path), today=next_day)
    assert st["positions"] == {"000651.XSHE": 1000}
    assert st["frozen"] == {}
    fresh = PaperBroker(db_path=str(broker.db_path), config=TradingConfig(initial_cash=CASH))
    pos = fresh.get_position("000651")
    assert (pos.total_volume, pos.available_volume) == (1000, 1000)
    assert all(r["is_unfrozen"] == 1 for r in _rows(broker, "t1_freeze"))
