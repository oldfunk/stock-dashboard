"""Q0 事实指数缺口分级（2026-12-29）：滞后未刷新 != 数据缺失。

复现现场：交易日傍晚、benchmark_daily 20:45 刷新 cron 未跑时，
market_facts 三个契约指数 close=None 但 asof=上一交易日、stale=True。
旧检查只看 close 判 FAIL，傍晚跑 Q0 必然假红。
"""
from scripts.q0_acceptance import index_gaps


def idx(code, name, close, asof):
    return {"code": code, "name": name, "close": close, "asof": asof,
            "stale": bool(asof and close is None)}


def test_all_present_no_gaps():
    indices = [idx("sh000001", "上证指数", 3100.0, "2026-12-29"),
               idx("sz399001", "深证成指", 10000.0, "2026-12-29"),
               idx("sz399006", "创业板指", 2100.0, "2026-12-29")]
    assert index_gaps(indices) == ([], [])


def test_stale_only_is_not_missing():
    indices = [idx("sh000001", "上证指数", None, "2026-12-28"),
               idx("sz399001", "深证成指", None, "2026-12-28"),
               idx("sz399006", "创业板指", 2100.0, "2026-12-29")]
    missing, stale = index_gaps(indices)
    assert missing == []
    assert stale == [{"name": "上证指数", "asof": "2026-12-28"},
                     {"name": "深证成指", "asof": "2026-12-28"}]


def test_no_data_at_all_is_missing():
    indices = [idx("sh000001", "上证指数", None, None),
               idx("sz399001", "深证成指", None, None),
               idx("sz399006", "创业板指", None, None)]
    missing, stale = index_gaps(indices)
    assert missing == ["上证指数", "深证成指", "创业板指"]
    assert stale == []


def test_non_contract_indices_ignored():
    indices = [idx("sh000300", "沪深300", None, None),
               idx("sh000922", "中证红利", None, "2026-12-28")]
    assert index_gaps(indices) == ([], [])
    assert index_gaps(None) == ([], [])
