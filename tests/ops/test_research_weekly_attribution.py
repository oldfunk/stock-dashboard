"""每周研究归因脚本：区间选择与 NAV 日提取。"""
from scripts import research_weekly_attribution as m


def test_next_period_after_last_end():
    assert m.next_period("2026-12-04", ["2026-12-07", "2026-12-11"],
                         "2026-09-28") == ("2026-12-05", "2026-12-11")


def test_next_period_no_new_nav():
    assert m.next_period("2026-12-04", ["2026-12-04"], "2026-09-28") is None


def test_next_period_first_uses_deployment_start():
    assert m.next_period(None, ["2026-09-29", "2026-09-30"],
                         "2026-09-28") == ("2026-09-28", "2026-09-30")


def test_next_period_needs_two_days():
    assert m.next_period("2026-12-04", ["2026-12-07"], "2026-09-28") is None


def test_next_period_no_days():
    assert m.next_period("2026-12-04", [], "2026-09-28") is None


def test_nav_days_filters_missing_value():
    payload = {"data": [
        {"timestamp": "2026-12-07 20:50", "total_value": 1.0},
        {"timestamp": "2026-12-08", "total_value": None},
    ]}
    assert m.nav_days(payload) == ["2026-12-07"]
