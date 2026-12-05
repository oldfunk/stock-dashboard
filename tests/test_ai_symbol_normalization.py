"""AI 计划 symbol 归一：`融捷股份(002192)` → `002192`（12-07 计划 #37 复盘）。"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from paper_trading.utils.markets import ai_symbol  # noqa: E402
from paper_trading.utils.ops_status import _plan_action_symbols  # noqa: E402


def test_ai_symbol_extracts_six_digit_code():
    assert ai_symbol("002192") == "002192"
    assert ai_symbol("融捷股份(002192)") == "002192"
    assert ai_symbol("002192.SZ") == "002192"
    assert ai_symbol(" 600519 ") == "600519"
    assert ai_symbol("920156.BJ") == "920156"


def test_plan_action_symbols_normalizes_names(tmp_path):
    db = tmp_path / "acct.db"
    with sqlite3.connect(db) as c:
        c.execute("CREATE TABLE agent_plans (id INTEGER PRIMARY KEY, plan_json TEXT)")
        c.execute("INSERT INTO agent_plans (id, plan_json) VALUES (1, ?)",
                  (json.dumps({"actions": [
                      {"action": "sell", "symbol": "融捷股份(002192)"},
                      {"action": "hold", "symbol": "天华新能(300390)"},
                      {"action": "buy", "symbol": "002709"},
                  ]}, ensure_ascii=False),))
    bridge = SimpleNamespace(broker=SimpleNamespace(db_path=str(db)))
    assert _plan_action_symbols(bridge) == {"002192", "002709"}
