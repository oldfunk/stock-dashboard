"""数据源能力矩阵探针的判定逻辑（hermetic，不联网）。"""
from scripts import ops_source_probe as p


def test_evaluate_expected_ok_failure():
    probes = {"kline_sina": {"920156": {"status": "empty"}}}
    failures, warnings = p.evaluate(
        probes, {("kline_sina", "920156"): "ok"})
    assert failures and "920156" in failures[0]
    assert warnings == []


def test_evaluate_unsupported_improvement_is_warning():
    probes = {"kline_sina": {"920305": {"status": "ok"}}}
    failures, warnings = p.evaluate(
        probes, {("kline_sina", "920305"): "unsupported"})
    assert failures == []
    assert warnings and "能力改善" in warnings[0]


def test_evaluate_variable_ignored():
    probes = {"kline_em": {"600519": {"status": "error"}}}
    failures, warnings = p.evaluate(
        probes, {("kline_em", "600519"): "variable"})
    assert failures == [] and warnings == []


def test_last_kline_handles_dicts_and_empty():
    assert p._last_kline([{"trade_date": "2026-12-04"}]) == "2026-12-04"
    assert p._last_kline([]) is None
