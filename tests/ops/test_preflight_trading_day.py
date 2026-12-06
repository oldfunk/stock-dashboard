"""开盘前预检（S2+运维）：计划/持仓/现金的纯逻辑测试。"""
import json
import sqlite3

from scripts import preflight_trading_day as p


def _paper(tmp_path):
    path = tmp_path / "paper.db"
    c = sqlite3.connect(path)
    c.executescript("""
    CREATE TABLE positions (symbol TEXT, total_volume INTEGER,
                            available_volume INTEGER, avg_cost REAL);
    CREATE TABLE agent_plans (id INTEGER PRIMARY KEY, plan_date TEXT,
                              status TEXT, plan_json TEXT, created_at TEXT);
    """)
    c.execute("INSERT INTO positions VALUES ('000848',200,200,7.46)")
    c.commit()
    c.close()
    return path


def _plan(path, actions, asof="2026-12-04", status="pending"):
    c = sqlite3.connect(path)
    c.execute("INSERT INTO agent_plans VALUES (29,'2026-12-07',?,?, 'x')",
              (status, json.dumps({"asof": asof, "actions": actions,
                                   "actions_rejected": [],
                                   "freshness": {"required": "2026-12-05"}})))
    c.commit()
    c.close()


def test_preflight_accepts_valid_sell(tmp_path):
    path = _paper(tmp_path)
    _plan(path, [{"action": "sell", "symbol": "000848", "volume": 200}])
    conn = p.ro(path)
    plan, failures, warnings = p.check_plan(conn, "2026-12-07", "2026-12-04")
    conn.close()
    assert failures == []
    assert plan["id"] == 29
    # required 12-05 是周末补计划，只记 note；--strict 不应因此失败
    assert warnings == []
    assert plan.get("notes")


def test_preflight_rejects_sell_over_available(tmp_path):
    path = _paper(tmp_path)
    _plan(path, [{"action": "sell", "symbol": "000848", "volume": 300}])
    conn = p.ro(path)
    _, failures, _ = p.check_plan(conn, "2026-12-07", "2026-12-04")
    conn.close()
    assert any("可用" in x for x in failures)


def test_preflight_rejects_odd_lot_buy(tmp_path):
    path = _paper(tmp_path)
    _plan(path, [{"action": "buy", "symbol": "600519", "volume": 150}])
    conn = p.ro(path)
    _, failures, _ = p.check_plan(conn, "2026-12-07", "2026-12-04")
    conn.close()
    assert any("100 股" in x for x in failures)
