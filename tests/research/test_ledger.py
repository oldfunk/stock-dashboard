"""研究证据总账/动作闭环测试（2026-12-19）。"""
import json

import pytest

from src.models import database as db_mod
from scripts import research_collectors as collectors
from src.research.ledger import LedgerError, ResearchLedger


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(db_mod, "get_db_path", lambda: str(tmp_path / "l.db"))
    db_mod.init_database()
    return db_mod


def _ev(**over):
    d = {
        "id": "EV-T1", "program_id": "H-006", "kind": "diagnostic",
        "asof": "2026-12-18", "status": "diagnostic",
        "conclusion": "测试结论", "metrics": {"passed": 27, "ok": True},
        "script": "scripts/x.py", "command": "python scripts/x.py",
        "data_source": "data.db", "artifacts": ["docs/x.md"],
        "next_action_ids": ["ACT-T1"],
    }
    d.update(over)
    return d


def _act(**over):
    d = {
        "id": "ACT-T1", "program_id": "H-006", "priority": 2,
        "title": "测试动作", "evidence_ids": ["EV-T1"], "owner": "mother",
        "notes": "n",
    }
    d.update(over)
    return d


def test_evidence_upsert_roundtrip_and_preserves_created_at(db):
    ledger = ResearchLedger()
    first = ledger.record_evidence(**_ev())
    assert first["metrics"]["passed"] == 27
    assert first["artifacts"] == ["docs/x.md"]
    assert first["next_action_ids"] == ["ACT-T1"]
    created = first["created_at"]

    second = ledger.record_evidence(**_ev(conclusion="新结论",
                                          metrics={"passed": 28}))
    assert second["conclusion"] == "新结论"
    assert second["metrics"] == {"passed": 28}
    assert second["created_at"] == created
    assert len(ledger.list_evidence("H-006")) == 1
    assert ledger.list_evidence("H-999") == []


def test_action_seed_done_not_reset_and_copy_safe(db):
    ledger = ResearchLedger()
    spec = _act()
    row, new = ledger.seed_action(spec)
    assert new is True and row["status"] == "open"
    spec["title"] = "外部修改不应影响已种子"
    done = ledger.mark_action_done("ACT-T1", "修复并验证")
    assert done["status"] == "done"
    assert done["completed_at"]
    assert "修复并验证" in done["notes"]
    again, new2 = ledger.seed_action(_act(title="尝试重置"))
    assert new2 is False
    assert again["status"] == "done" and again["title"] == "测试动作"
    assert ledger.open_actions("H-006") == []

    ledger.record_action(**_act(id="ACT-T0", priority=1, title="更急"))
    ledger.record_action(**_act(id="ACT-T2", priority=3, title="较缓"))
    opens = ledger.open_actions("H-006")
    assert [a["id"] for a in opens] == ["ACT-T0", "ACT-T2"]


def test_reopen_action_clears_completed_at(db):
    ledger = ResearchLedger()
    row = ledger.record_action(**_act(id="ACT-REOPEN", status="done"))
    assert row["completed_at"] is not None
    reopened = ledger.record_action(**_act(id="ACT-REOPEN", status="open",
                                           title="重新打开"))
    assert reopened["status"] == "open"
    assert reopened["completed_at"] is None


def test_ledger_validation_fail_closed(db):
    ledger = ResearchLedger()
    with pytest.raises(LedgerError):
        ledger.record_evidence(**_ev(id="", conclusion="x"))
    with pytest.raises(LedgerError):
        ledger.record_evidence(**_ev(status="bogus"))
    with pytest.raises(LedgerError):
        ledger.record_evidence(**_ev(metrics={"bad": object()}))
    with pytest.raises(LedgerError):
        ledger.record_evidence(**_ev(metrics={"bad": float("nan")}))
    with pytest.raises(LedgerError):
        ledger.record_evidence(**_ev(artifacts="docs/x.md"))
    with pytest.raises(LedgerError):
        ledger.record_action(**_act(priority=0))
    with pytest.raises(LedgerError):
        ledger.record_action(**_act(status="bogus"))
    with pytest.raises(LedgerError):
        ledger.mark_action_done("不存在")
    assert ledger.list_evidence() == []


def test_collectors_map_real_script_shapes(db, monkeypatch):
    rep = {
        "asof": "2026-12-18", "fresh_snapshot_rows": 795,
        "prefilter_passers": 793,
        "funnel": {"passed": 27, "pass_rate_pct": 3.4,
                   "first_failure": {"ROE_CURRENT": 688}},
        "validation": {"exact": True, "matched": 27,
                       "screening_result_rows": 27},
        "sector": {"candidates_top5_share_pct": 25.22,
                   "passers_top5_share_pct": 51.85},
        "vintage": {
            "matched_report_dates_top": [["2026-03-31", 792]],
            "latest_report_dates_top": [["2026-09-30", 793]],
            "latest_field_sensitivity": {"passed": 125},
        },
    }
    monkeypatch.setattr(
        "scripts.h006_funnel_diagnostics.run_diagnostics",
        lambda *a, **k: rep)
    ev = collectors.collect_h006("data/db/x.db", asof="2026-12-18")
    assert ev["id"] == "EV-H006-P0" and ev["program_id"] == "H-006"
    assert ev["metrics"] == rep
    assert "初筛 793" in ev["conclusion"] and "7门通过 27" in ev["conclusion"]
    assert "exact=True" in ev["conclusion"]
    assert ResearchLedger().record_evidence(**ev)["metrics"]["funnel"][
        "passed"] == 27

    h4 = {
        "n_rows": 2571, "models": {
            "value_quality": {"horizons": {
                "20": {"n": 1985, "bucket_coef": {"80-90": -0.0762},
                       "bucket_ci95": {"80-90": [-0.0979, -0.0526]}},
                "60": {"n": 1049, "bucket_coef": {"80-90": -0.1974},
                       "bucket_ci95": {"80-90": [-0.3024, -0.1375]}},
            }},
        },
    }
    ev4 = collectors.collect_h004b_json(h4, "h004b.json")
    assert ev4["id"] == "EV-H004B" and ev4["metrics"] == h4
    assert "-7.62pp" in ev4["conclusion"]
    assert "-19.74pp" in ev4["conclusion"]

    h3 = {
        "n_screening": 2571, "score_buckets": {},
        "correlations": {"score_excess_20": -0.286,
                         "score_excess_60": -0.0932},
        "neutralized_date_fe": {
            "20": {"score_beta_per_sd": -0.0105,
                   "score_ci95": [-0.018, -0.0034]}},
        "bucket_neutral": {"20": {"coef": {"80-90": -0.0554}}},
    }
    ev3 = collectors.collect_h003_json(h3, "h003.json")
    assert ev3["id"] == "EV-H003"
    assert "-0.286" in ev3["conclusion"]
    with pytest.raises(ValueError):
        collectors.collect_h003_json({})
    with pytest.raises(ValueError):
        collectors.collect_h004b_json({})


def test_cli_sync_seed_show_and_done(db, monkeypatch, capsys):
    from scripts import research_ledger as cli

    assert cli.main(["sync", "--skip-h006", "--json"]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["recorded"] == []
    assert set(rep["inserted"]) == {a["id"] for a in collectors.ACTION_SEEDS}

    assert cli.main(["show", "--json"]) == 0
    show = json.loads(capsys.readouterr().out)
    assert show["evidence"] == []
    assert len(show["actions"]) == len(collectors.ACTION_SEEDS)

    assert cli.main(["done", "ACT-H006-P11", "--note", "done-note",
                     "--json"]) == 0
    row = json.loads(capsys.readouterr().out)
    assert row["status"] == "done" and "done-note" in row["notes"]
    assert cli.main(["next", "--json"]) == 0
    nxt = json.loads(capsys.readouterr().out)
    assert all(a["id"] != "ACT-H006-P11" for a in nxt["actions"])
    assert cli.main(["done", "NOPE"]) == 2
