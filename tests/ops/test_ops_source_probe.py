"""数据源能力矩阵探针的判定逻辑（hermetic，不联网）。"""
from scripts import ops_source_probe as p
from src.data_source_policy import kline_chain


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


def test_rows_status_distinguishes_stale_from_ok():
    rows = [{"trade_date": "2019-01-30"}]
    assert p._rows_status(rows, "2026-11-28")[0] == "stale"
    rows = [{"trade_date": "2026-12-04"}]
    assert p._rows_status(rows, "2026-11-28")[0] == "ok"
    assert p._rows_status([], "2026-11-28")[0] == "empty"


def test_probe_expectations_align_with_source_policy():
    """探针与 fetch_kline_data 共用同一份源链，防止两处漂移。"""
    assert "sina" in kline_chain("920156")
    assert "tx" not in kline_chain("920156")
    assert p.EXPECTED[("kline_sina", "920156")] == "ok"
    assert p.EXPECTED[("kline_tx", "920305")] == "unsupported"


def test_evaluate_stale_improved_to_ok_is_warning():
    probes = {"index_sina": {"sh000922": {"status": "ok"}}}
    failures, warnings = p.evaluate(
        probes, {("index_sina", "sh000922"): "stale"})
    assert failures == [] and warnings and "能力改善" in warnings[0]
