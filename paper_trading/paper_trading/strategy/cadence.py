"""周频调仓节奏（立项口径：日频选股、周复盘调仓、持有 10–30 个交易日）。

集中定义“哪一天算本周调仓日”，避免 AI prompt、执行闸、条件单、规则引擎
各写一套。默认周一；若周一休市，则顺延到本周第一个交易日。
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Callable, Optional, Set

from paper_trading.utils.trading_calendar import as_date, is_trading_day


def first_trading_day_of_week(
    day: date | datetime | str,
    *,
    holidays: Optional[Set[str]] = None,
    is_open: Optional[Callable[[date], bool]] = None,
) -> Optional[date]:
    """返回该 ISO 周的第一个交易日（周一~周五内找）；整周休市返回 None。

    `is_open` 仅用于测试注入；缺省走 `is_trading_day`（缓存日历 + holidays）。
    """
    d = as_date(day)
    monday = d - timedelta(days=d.weekday())
    check = is_open or (lambda x: is_trading_day(x, holidays))
    for i in range(5):
        cand = monday + timedelta(days=i)
        if check(cand):
            return cand
    return None


def is_rebalance_day(
    day: date | datetime | str,
    *,
    weekday: int = 0,
    holidays: Optional[Set[str]] = None,
    is_open: Optional[Callable[[date], bool]] = None,
) -> bool:
    """是否为本周调仓日。

    `weekday` 是“期望的调仓星期”（0=周一，4=周五）。若该星期休市，顺延到
    本周下一个交易日；因此节假日不会让本周没有调仓日。
    """
    try:
        wd = int(weekday)
    except (TypeError, ValueError):
        wd = 0
    wd = max(0, min(4, wd))
    d = as_date(day)
    monday = d - timedelta(days=d.weekday())
    check = is_open or (lambda x: is_trading_day(x, holidays))
    for i in range(wd, 5):
        cand = monday + timedelta(days=i)
        if check(cand):
            return d == cand
    # 期望星期之后都休市：回退到本周最后一个交易日（不能整周没有调仓日）
    for i in range(wd - 1, -1, -1):
        cand = monday + timedelta(days=i)
        if check(cand):
            return d == cand
    return False
