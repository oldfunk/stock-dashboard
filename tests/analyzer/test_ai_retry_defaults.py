"""AI 重试默认值：4 次 / 5-15-30-60s 的中庸退避（2026-12-07）。"""
from src.analyzer import ai_analyzer as m


def test_default_backoff_schedule_is_moderate():
    assert m.BACKOFF_SCHEDULE[:4] == [5, 15, 30, 60]
    assert len(m.BACKOFF_SCHEDULE) >= 4


def test_default_max_retries_is_four():
    an = m.AiAnalyzer({})
    assert an.max_retries == 4
    assert an.timeout == 300.0


def test_max_retries_capped_by_schedule_length():
    an = m.AiAnalyzer({"max_retries": 999})
    assert an.max_retries == len(m.BACKOFF_SCHEDULE)
