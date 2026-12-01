"""T136：issue #9 分时采集配置/面板提示/第二实例 cron 的测试。"""
import paper_trading.cli as hb
import paper_trading.dashboard as d


def _bridge(tmp_path):
    b = hb.TradingBridge(data_db=str(tmp_path / "data.db"),
                         account_db=str(tmp_path / "acct.db"),
                         config_path="/nonexistent.yaml",
                         secrets_path=str(tmp_path / "s.json"))
    return b


def test_intraday_payload_disabled_note(tmp_path):
    b = _bridge(tmp_path)
    out = d._intraday_payload(b.account_db_path, b.data_db, "2026-12-01",
                              enabled=False)
    assert out["available"] is False
    assert out["intraday_enabled"] is False
    assert "未启用" in out["note"]


def test_intraday_payload_enabled_but_no_data(tmp_path):
    b = _bridge(tmp_path)
    out = d._intraday_payload(b.account_db_path, b.data_db, "2026-12-01",
                              enabled=True)
    assert out["available"] is False
    assert out["intraday_enabled"] is True
    assert "已启用" in out["note"] and "无分钟线" in out["note"]


def test_intraday_config_auto_without_heartbeat_is_disabled(tmp_path, monkeypatch):
    monkeypatch.setattr("paper_trading.dashboard.load_config",
                        lambda *a, **k: {"raw": {"data": {"intraday_enabled": "auto"}}})
    monkeypatch.setattr("paper_trading.utils.heartbeat.age", lambda *a, **k: None)
    assert d._intraday_enabled(None) is False


def test_intraday_config_true_is_enabled(tmp_path, monkeypatch):
    monkeypatch.setattr("paper_trading.dashboard.load_config",
                        lambda *a, **k: {"raw": {"data": {"intraday_enabled": True}}})
    assert d._intraday_enabled(None) is True


def test_intraday_config_false_is_disabled(tmp_path, monkeypatch):
    monkeypatch.setattr("paper_trading.dashboard.load_config",
                        lambda *a, **k: {"raw": {"data": {"intraday_enabled": False}}})
    assert d._intraday_enabled(None) is False


def test_intraday_auto_sees_existing_minute_bars(tmp_path, monkeypatch):
    monkeypatch.setattr("paper_trading.dashboard.load_config",
                        lambda *a, **k: {"raw": {"data": {"intraday_enabled": "auto"}}})
    monkeypatch.setattr("paper_trading.utils.heartbeat.age", lambda *a, **k: None)
    db = tmp_path / "data.db"
    import sqlite3
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE minute_bars (ts TEXT)")
    conn.execute("INSERT INTO minute_bars VALUES ('2026-12-01T09:30')")
    conn.commit()
    conn.close()
    assert d._intraday_enabled(str(db)) is True
