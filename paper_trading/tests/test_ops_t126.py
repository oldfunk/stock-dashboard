"""T126：运维巡检（自动备份轮转/新鲜度 + ops check 聚合）。"""
from datetime import datetime, timedelta
from pathlib import Path

import paper_trading.cli as hb
from paper_trading.utils import ledger_backup as lb
from paper_trading.utils import ops_status as ops


def _bridge(tmp_path):
    return hb.TradingBridge(data_db=str(tmp_path / "data.db"),
                            account_db=str(tmp_path / "acct.db"),
                            config_path="/nonexistent.yaml",
                            secrets_path=str(tmp_path / "s.json"))


def test_backup_keep_prunes_only_primary(tmp_path):
    b = _bridge(tmp_path)
    bk = tmp_path / "bk"
    for stamp in ("20260101T000000", "20260102T000000", "20260103T000000"):
        out = lb.backup(b.broker.db_path, out_dir=bk, stamp=stamp, keep=2)
        assert out["ok"] is True
    names = sorted(p.name for p in bk.glob("acct.*.db"))
    assert names == ["acct.20260102T000000.db", "acct.20260103T000000.db"]

    # 安全副本/演练副本不参与轮转
    safety = bk / "acct.pre-restore.20260103T000000.db"
    safety.write_bytes(b"x")
    drill = bk / "acct.drill.db"
    drill.write_bytes(b"x")
    out = lb.backup(b.broker.db_path, out_dir=bk, stamp="20260104T000000", keep=1)
    names = sorted(p.name for p in bk.glob("acct.*.db"))
    assert "acct.20260104T000000.db" in names
    assert safety.name in names and drill.name in names


def test_backup_status_freshness_and_missing(tmp_path):
    b = _bridge(tmp_path)
    bk = tmp_path / "bk"
    miss = lb.backup_status(b.broker.db_path, out_dir=bk)
    assert miss["ok"] is False and miss["reason"] == "备份目录不存在"

    lb.backup(b.broker.db_path, out_dir=bk, stamp="20260101T000000")
    st = lb.backup_status(b.broker.db_path, out_dir=bk, max_age_hours=26)
    assert st["ok"] is True and st["count"] == 1
    assert st["integrity"] == "ok"
    stale = lb.backup_status(b.broker.db_path, out_dir=bk, max_age_hours=26,
                             now=datetime.now() + timedelta(hours=30))
    assert stale["ok"] is False and "未更新" in stale["reason"]


def test_ops_heartbeat_requires_rq_tick_only_when_rqalpha(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(
        "paper_trading.utils.heartbeat.probe",
        lambda **kw: seen.append(kw) or {
            "checks": {}, "unhealthy": [], "healthy": True})

    def _run(executor):
        cfg = tmp_path / f"{executor}.yaml"
        cfg.write_text(f"engine:\n  executor: {executor}\n", encoding="utf-8")
        (tmp_path / executor).mkdir(exist_ok=True, parents=True)
        b = _bridge(tmp_path / executor)
        b.config_path = str(cfg)
        ops.build_status(b, backup_dir=tmp_path / "bk", check_quote=False,
                         heartbeat_path=tmp_path / "hb.json")
        return seen[-1].get("thresholds") or {}

    assert _run("rqalpha").get("rq_tick") == 900
    assert "rq_tick" not in _run("legacy")


def test_ops_passes_engine_enabled_flag_to_heartbeat(monkeypatch, tmp_path):
    from datetime import datetime

    b = _bridge(tmp_path)
    seen = {}

    def fake_probe(**kw):
        seen.update(kw)
        return {"checks": {}, "unhealthy": [], "healthy": True}

    monkeypatch.setattr("paper_trading.utils.heartbeat.probe", fake_probe)
    out = ops.build_status(b, backup_dir=tmp_path / "bk", check_quote=False,
                           now=datetime(2026, 11, 30, 10, 0))
    assert out["ok"] is False          # 没备份仍是红
    assert seen.get("engine_enabled") is False


def test_ops_check_red_without_backup_then_green(tmp_path):
    b = _bridge(tmp_path)
    out = ops.build_status(b, backup_dir=tmp_path / "bk",
                           max_backup_age_hours=26,
                           heartbeat_path=tmp_path / "hb.json",
                           now=datetime(2026, 12, 3, 3, 0))
    assert out["ok"] is False
    assert "backup" in out["red"]
    assert "backup" in [c["id"] for c in out["checks"]]

    lb.backup(b.broker.db_path, out_dir=tmp_path / "bk", stamp="20260101T000000")
    out2 = ops.build_status(b, backup_dir=tmp_path / "bk",
                            max_backup_age_hours=26,
                            heartbeat_path=tmp_path / "hb.json",
                            now=datetime(2026, 12, 3, 3, 0))
    assert out2["ok"] is True
    ids = {c["id"]: c for c in out2["checks"]}
    assert ids["backup"]["status"] == "green"
    assert ids["risk"]["status"] == "green"

    p = ops.write_status(out2, tmp_path / "ops.json")
    assert Path(p).exists()
    assert ops.read_status(tmp_path / "ops.json")["ok"] is True

def test_ops_intraday_disabled_is_skip(monkeypatch, tmp_path):
    b = _bridge(tmp_path)
    monkeypatch.setattr(
        "paper_trading.utils.config.load_config",
        lambda *a, **k: {"raw": {"data": {"intraday_enabled": False}}})
    out = ops.build_status(b, backup_dir=tmp_path / "bk", check_quote=False)
    ids = {c["id"]: c for c in out["checks"]}
    assert ids["intraday"]["status"] == "skip"
    assert "不是故障" in ids["intraday"]["detail"]


def test_ops_intraday_enabled_stale_is_warn(monkeypatch, tmp_path):
    b = _bridge(tmp_path)
    monkeypatch.setattr(
        "paper_trading.utils.config.load_config",
        lambda *a, **k: {"raw": {"data": {"intraday_enabled": True}}})
    monkeypatch.setattr(
        "paper_trading.utils.heartbeat.probe",
        lambda **kw: {"checks": {"minute": {"ok": False, "state": "stale",
                                            "age_sec": 1800}},
                      "unhealthy": ["minute"], "healthy": False})
    out = ops.build_status(b, backup_dir=tmp_path / "bk", check_quote=False)
    ids = {c["id"]: c for c in out["checks"]}
    assert ids["intraday"]["status"] == "warn"
    assert "1800s" in ids["intraday"]["detail"]


def test_ops_intraday_enabled_ok_is_green(monkeypatch, tmp_path):
    b = _bridge(tmp_path)
    monkeypatch.setattr(
        "paper_trading.utils.config.load_config",
        lambda *a, **k: {"raw": {"data": {"intraday_enabled": True}}})
    monkeypatch.setattr(
        "paper_trading.utils.heartbeat.probe",
        lambda **kw: {"checks": {"minute": {"ok": True, "state": "ok",
                                            "age_sec": 120}},
                      "unhealthy": [], "healthy": True})
    out = ops.build_status(b, backup_dir=tmp_path / "bk", check_quote=False)
    ids = {c["id"]: c for c in out["checks"]}
    assert ids["intraday"]["status"] == "green"
