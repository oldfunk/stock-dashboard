"""业绩报表报告期选择回归（2026-12-19）：必须取最新可用期，不能升序返回 Q1。"""
from datetime import datetime
from types import SimpleNamespace

from src.collector.akshare_fetcher import _find_latest_yjbb_date


class _DF:
    def __init__(self, n):
        self.n = n

    def __len__(self):
        return self.n


def test_find_latest_yjbb_date_prefers_newest_period():
    calls = []

    def yjbb(date):
        calls.append(date)
        return _DF(6000 if date in ("20260331", "20260630", "20260930")
                   else 0)

    ak = SimpleNamespace(stock_yjbb_em=yjbb)
    got = _find_latest_yjbb_date(ak, now=datetime(2026, 12, 19))
    assert got == "20260930"
    assert calls == ["20260930"]  # 命中最新期即停止，不再先拿 20260331


def test_find_latest_yjbb_date_skips_error_and_small_periods():
    calls = []

    def yjbb(date):
        calls.append(date)
        if date == "20260930":
            raise RuntimeError("source down")
        if date == "20260630":
            return _DF(1000)  # 未达 >1000 门槛
        if date == "20260331":
            return _DF(2000)
        return _DF(0)

    got = _find_latest_yjbb_date(SimpleNamespace(stock_yjbb_em=yjbb),
                                 now=datetime(2026, 12, 19))
    assert got == "20260331"
    assert calls[:3] == ["20260930", "20260630", "20260331"]


def test_find_latest_yjbb_date_excludes_future_quarters_and_falls_back():
    calls = []

    def yjbb(date):
        calls.append(date)
        return _DF(0)

    got = _find_latest_yjbb_date(SimpleNamespace(stock_yjbb_em=yjbb),
                                 now=datetime(2026, 5, 1))
    assert got == "20260331"
    assert "20260630" not in calls
    assert "20251231" in calls
