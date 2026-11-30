"""财务增量采集：按披露截止日判断，不再用 60 天硬窗口。"""
from __future__ import annotations

from datetime import date

from src.collector.akshare_fetcher import expected_latest_report


def test_expected_report_boundaries():
    assert expected_latest_report(date(2026, 4, 29)) == "2025-09-30"
    assert expected_latest_report(date(2026, 4, 30)) == "2026-03-31"
    assert expected_latest_report(date(2026, 8, 31)) == "2026-06-30"
    assert expected_latest_report(date(2026, 10, 31)) == "2026-09-30"
    assert expected_latest_report(date(2026, 11, 30)) == "2026-09-30"


def test_q3_report_not_stale_on_nov_30():
    expected = expected_latest_report(date(2026, 11, 30))
    assert "2026-09-30" >= expected          # 不应再触发全量重拉
    assert "2026-06-30" < expected           # 旧报告才需要补
