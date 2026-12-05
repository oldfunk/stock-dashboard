"""Sina 日线的北交所行为：**按单只代码**判空壳，不按整个市场一刀切。

2026-10-31 的旧取证只测了 920305（停牌），于是 2026-11-03 把整个北交所判成
“Sina 不支持”。2026-12-05 实测 920156/920000 等 920 号段有完整日线，只有
920305 这类停牌票抛 `JSONDecodeError`。本文件钉住：
- 单只 `JSONDecodeError` -> `SourceUnsupportedError`（调用方 skip，不记
  no_data、不白等 5/10/20s 退避）；
- 有数据的 BJ 代码正常双拉；
- 主循环对单只跳过仍不写进度表（换源重跑不被堵死）。
"""

import json

import pytest

from src.models import database as db_mod
from src.collector.akshare_fetcher import SourceUnsupportedError


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(db_mod, "get_db_path", lambda: str(tmp_path / "d.db"))
    db_mod.init_database()
    return db_mod


def _annual(code):
    db_mod.FinancialHistoryDAO().batch_save([{
        "stock_code": code, "report_date": "2025-12-31", "roe": 10.0,
    }])


def _no_network(monkeypatch):
    """Sina 返回空壳（JSONDecodeError），不是“整个北交所都失败”。"""
    from scripts import backfill_price_history as s
    from src.collector import sina_price as sp
    calls = []

    def _raise_json(*a, **k):
        calls.append(a)
        raise json.JSONDecodeError("No value to decode", "", 0)

    monkeypatch.setattr(sp, "_sina_daily", _raise_json)
    sleeps = []
    monkeypatch.setattr(sp.time, "sleep", lambda x: sleeps.append(x))
    return s, calls, sleeps


def test_bj_empty_shell_skips_per_code_without_backoff(monkeypatch):
    s, calls, sleeps = _no_network(monkeypatch)
    with pytest.raises(SourceUnsupportedError) as ei:
        s.fetch_kline_sina_adjusted("920305", "2016-01-01")
    assert "920305" in str(ei.value)
    assert len(calls) == 1, "单只空壳只试一次；不能白等 5/10/20s"
    assert sleeps == [], "单只结构性跳过不消耗退避"


def test_bj_akshare_demjson_error_is_per_code(monkeypatch):
    """akshare 的 demjson.JSONDecodeError 不是标准 json 类，也要按单只空壳处理。"""
    from scripts import backfill_price_history as s
    from src.collector import sina_price as sp

    class JSONDecodeError(Exception):
        pass

    calls = []

    def _raise(*a, **k):
        calls.append(a)
        raise JSONDecodeError("No value to decode")

    monkeypatch.setattr(sp, "_sina_daily", _raise)
    with pytest.raises(SourceUnsupportedError):
        s.fetch_kline_sina_adjusted("920305", "2016-01-01")
    assert len(calls) == 1


def test_bj_supported_code_pulls_rows(monkeypatch):
    """920156 这类有数据的 BJ 必须正常双拉，不能再被整体守卫挡住。"""
    from scripts import backfill_price_history as s
    from src.collector import sina_price as sp
    calls = []

    def fake(code, adjust, start_date, end_date=None):
        calls.append((code, adjust))
        if adjust == "":
            return [{"trade_date": "2026-12-03", "close": 30.0},
                    {"trade_date": "2026-12-04", "close": 30.57}]
        return [{"trade_date": "2026-12-03", "open": 300.0, "close": 300.0,
                 "high": 310.0, "low": 290.0},
                {"trade_date": "2026-12-04", "open": 305.0, "close": 305.7,
                 "high": 315.0, "low": 295.0}]

    monkeypatch.setattr(sp, "_sina_daily", fake)
    rows = s.fetch_kline_sina_adjusted("920156", "2026-12-01")
    assert [r["close"] for r in rows] == [30.0, 30.57]
    assert [c[1] for c in calls] == ["", "hfq"]


def test_sh_and_sz_still_pull_usually(monkeypatch):
    """守卫只挡 BJ：沪深仍走原路（两拉 + 三列模型），不能顺手把老逻辑改坏。"""
    from src.collector import sina_price as sp
    s, calls, _ = _no_network(monkeypatch)

    def fake(code, adjust, start_date, end_date=None):
        calls.append((code, adjust))
        if adjust == "":
            return [{"trade_date": "2020-01-02", "close": 10.0, "volume": 1},
                    {"trade_date": "2020-01-03", "close": 11.0, "volume": 2}]
        return [{"trade_date": "2020-01-02", "open": 100.0, "close": 100.0,
                 "high": 110.0, "low": 90.0},
                {"trade_date": "2020-01-03", "open": 110.0, "close": 110.0,
                 "high": 120.0, "low": 100.0}]

    monkeypatch.setattr(sp, "_sina_daily", fake)
    rows = s.fetch_kline_sina_adjusted("600519", "2020-01-01")
    assert [r["close"] for r in rows] == [10.0, 11.0]
    assert [c[1] for c in calls] == ["", "hfq"], "不复权 + 后复权两拉不变"


@pytest.mark.parametrize("code", ["920305", "830799", "871981", "430139"])
def test_all_four_bj_number_ranges_attempt_then_skip(monkeypatch, code):
    """四个 BJ 号段都走同一套单只逻辑：试一次，空壳才 skip。"""
    s, calls, sleeps = _no_network(monkeypatch)
    with pytest.raises(SourceUnsupportedError):
        s.fetch_kline_sina_adjusted(code, "2016-01-01")
    assert len(calls) == 1 and sleeps == []


def test_price_history_loop_skips_bj_without_touching_progress(db, monkeypatch,
                                                               capsys):
    """主循环侧：BJ 记 skip（含 skip_reasons），进度表一行都不写。

    `no_data` 会被 `pending_codes()` 默认排除、`partial` 每轮重跑——两者都不是
    "这个源供不了"的记账，所以断言的是**进度表为空**，不是某个状态。
    """
    from scripts import backfill_price_history as s
    _no_network(monkeypatch)
    _annual("920305")
    _annual("830799")
    monkeypatch.setattr("sys.argv", ["backfill", "--all", "--sleep", "0",
                                     "--source", "sina"])
    assert s.main() == 0
    summary = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert summary["targets"] == 2
    assert (summary["done"], summary["no_data"], summary["partial"]) == (0, 0, 0)
    assert summary["skipped"] == 2
    assert summary["skip_reasons"] == {"sina_unsupported_bj": 2}
    with db.db_conn() as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM backfill_progress WHERE task='price_history'"
        ).fetchone()[0] == 0, "结构性跳过不写进度"
        assert conn.execute(
            "SELECT COUNT(*) FROM kline_daily").fetchone()[0] == 0

    # 不写进度的后果：下一轮仍然会再试（换 --source akshare 就能真补）
    from src.collector.akshare_fetcher import SourceUnsupportedError
    monkeypatch.setattr(
        s, "fetch_kline_data",
        lambda *a, **k: (_ for _ in ()).throw(SourceUnsupportedError("test")))
    monkeypatch.setattr("sys.argv", ["backfill", "--all", "--sleep", "0"])
    assert s.main() == 0
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])[
        "targets"] == 2


def test_bj_skip_does_not_feed_the_circuit_breaker(db, monkeypatch, capsys):
    """连续失败熔断数的是"上游抽风"，结构性跳过不是失败：5 只 BJ + 阈值 2 也不该中止。"""
    from scripts import backfill_price_history as s
    _no_network(monkeypatch)
    for code in ("920000", "920001", "920002", "920003", "920004"):
        _annual(code)
    monkeypatch.setattr("sys.argv", ["backfill", "--all", "--sleep", "0",
                                     "--max-consecutive-failures", "2"])
    assert s.main() == 0
    summary = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert summary["aborted"] is False
    assert summary["skipped"] == 5 and summary["partial"] == 0


def test_price_depth_counts_bj_as_unsupported_not_progress(db, monkeypatch):
    """深度回填的目标集来自"已有 kline 的票"，BJ 已被 akshare 源回填过 → 会进目标集。

    那里同样不许记 no_data/partial：等 BJ 早段源接上，这些票还得能进来。
    """
    from scripts import backfill_price_depth as d
    with db.db_conn() as conn:
        for day, px in (("2016-01-04", 1), ("2016-01-05", 2)):
            conn.execute(
                "INSERT INTO kline_daily (code, trade_date, open, close, high,"
                " low, volume, amount, close_raw, close_adj, close_qfq)"
                " VALUES ('920305', ?, ?, ?, ?, ?, 0, 0, ?, ?, ?)",
                (day, px, px, px, px, px, px, px))
    calls = []
    monkeypatch.setattr(d, "fetch_kline_sina_adjusted",
                         lambda *a, **k: calls.append(a) or _raise_bj())
    summary = d.run(target_start="2005-01-01", sleep=0.0)
    assert summary["skipped_unsupported"] == 1
    assert (summary["done"], summary["no_data"], summary["partial"]) == (0, 0, 0)
    assert summary["rows_added"] == 0
    with db.db_conn() as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM backfill_progress WHERE task='price_depth'"
        ).fetchone()[0] == 0, "结构性跳过不写进度"


def _raise_bj():
    raise SourceUnsupportedError("Sina 日线不支持北交所代码（测试桩）")
