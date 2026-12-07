"""m3 心跳：engine.enabled=false 的实例不应因 engine 不跳假红。"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from paper_trading.utils import m3_verify as mv  # noqa: E402


def _hb(tmp_path, engine_ts):
    p = tmp_path / "heartbeat.json"
    p.write_text(json.dumps({
        "engine": {"ts": engine_ts, "ok": True, "detail": "test"},
        "agent": {"ts": "2026-12-07T09:55:00", "ok": True, "detail": "tick"},
    }), encoding="utf-8")
    return p


def test_engine_disabled_skips_stale_engine_heartbeat(tmp_path):
    p = _hb(tmp_path, "2026-11-30T14:27:03")
    r = mv.check_heartbeat(p, now=datetime(2026, 12, 7, 10, 30),
                           executor="legacy", engine_enabled=False)
    assert r["status"] != "red", r
    assert "engine.enabled=false" in r["detail"]


def test_engine_enabled_still_requires_fresh_heartbeat(tmp_path):
    p = _hb(tmp_path, "2026-11-30T14:27:03")
    r = mv.check_heartbeat(p, now=datetime(2026, 12, 7, 10, 30),
                           executor="legacy", engine_enabled=True)
    assert r["status"] == "red" and "engine" in r["detail"], r
