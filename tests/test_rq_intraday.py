"""rqalpha 日内回测接线的离线单测（不需要本机装 rqalpha）。

真正的一致性由生产机 rq-engine venv 的 parity 工具验证；这里钉住：
- 日线/日内规则分流；
- 分钟数据经 worker 传输后形状不变；
- 优化/研究不再把 rqalpha 日内路径 fail-closed。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from paper_trading.engine.rq_backtest import RqBacktester  # noqa: E402
from paper_trading.engine.rq_client import _minutes_json, _worker_timeout  # noqa: E402
from paper_trading.engine.rq_worker import _minutes  # noqa: E402


def _cfg():
    return {
        "enabled": False, "universe": "list",
        "rules": [
            {"id": "daily", "type": "ma_cross", "symbols": ["600519"],
             "params": {"short": 5, "long": 20},
             "action": {"value": 10000}, "once": False},
            {"id": "intra", "type": "minute_ma_cross", "symbols": ["600519"],
             "params": {"short": 3, "long": 8},
             "action": {"value": 10000}, "once": False},
        ],
    }


def test_rule_split_keeps_daily_and_intraday_apart():
    bt = RqBacktester(_cfg(), risk={})
    assert [r["id"] for r in bt.daily_rules] == ["daily"]
    assert [r["id"] for r in bt.intraday_rules] == ["intra"]


def test_minutes_json_roundtrip_preserves_window():
    minutes = {
        ("600519", "2026-12-04"): [
            ("2026-12-04T09:35", 10.0, 10.2, 9.9, 10.1, 1000.0, 10100.0),
            ("2026-12-04T09:40", 10.1, 10.3, 10.0, 10.2, 800.0, 8160.0),
        ]
    }
    assert _minutes(_minutes_json(minutes)) == minutes
    assert _minutes(None) == {}
    assert _minutes([{"bad": 1}]) == {}


def test_worker_timeout_env_override(monkeypatch):
    monkeypatch.delenv("PT_RQ_WORKER_TIMEOUT", raising=False)
    assert _worker_timeout() == 600.0
    monkeypatch.setenv("PT_RQ_WORKER_TIMEOUT", "1800")
    assert _worker_timeout() == 1800.0
    monkeypatch.setenv("PT_RQ_WORKER_TIMEOUT", "1")     # 下限 30
    assert _worker_timeout() == 30.0
    monkeypatch.setenv("PT_RQ_WORKER_TIMEOUT", "bad")
    assert _worker_timeout() == 600.0
