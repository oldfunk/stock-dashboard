"""T120：安全复核只读检查（B3）。"""
import json
import os
from pathlib import Path

from paper_trading.utils.security_audit import audit

ROOT = Path(__file__).resolve().parents[1]


def _secrets(tmp_path, token="x" * 40, key="sk-test"):
    p = tmp_path / "secrets.local.json"
    p.write_text(json.dumps({"admin_token": token,
                             "provider": {"preset": "deepseek",
                                          "api_key": key}}), encoding="utf-8")
    # POSIX 上 audit 要求 secrets 为 0600（Windows 只 warn）；Linux 生产
    # release-gate 会跑这条用例，fixture 必须模拟“配置正确”的权限。
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass
    return p


def test_audit_passes_local_secrets(tmp_path):
    sp = _secrets(tmp_path)
    (tmp_path / "config.yaml").write_text("strategy:\n  active: general\n",
                                          encoding="utf-8")
    out = audit(tmp_path, secrets_path=str(sp))
    assert out["ok"] is True
    checks = {c["id"]: c for c in out["checks"]}
    assert checks["admin-token"]["ok"] is True
    assert checks["config-no-secrets"]["ok"] is True
    # 非 git 仓库：忽略检查只 warn，不 fail
    assert checks["secrets-gitignored"]["level"] == "warn"


def test_rotate_token_invalidates_old(tmp_path):
    """G4-3 密钥轮换：新口令写入后旧口令立即失效，面板写入口径同步。"""
    import paper_trading.dashboard as d
    from paper_trading.llm.secrets import load_secrets
    from paper_trading.utils.security_audit import rotate_token

    sp = _secrets(tmp_path, token="a" * 40)
    old = load_secrets(str(sp))["admin_token"]

    out = rotate_token(str(sp))
    assert out["ok"] and out["rotated"] is True
    assert out["token"] != old and len(out["token"]) >= 32
    assert load_secrets(str(sp))["admin_token"] == out["token"]

    h = d.Handler.__new__(d.Handler)
    h.secrets_path = str(sp)
    h.headers = {}
    assert h._admin_ok({"admin_token": out["token"]}) is True
    assert h._admin_ok({"admin_token": old}) is False
    assert h._admin_ok({}) is False


def test_cli_rotate_token(tmp_path):
    """CLI 走同一函数；--json 输出新口令但不得写进账本/日志（这里只验形态）。"""
    import subprocess
    import sys

    from paper_trading.llm.secrets import load_secrets

    sp = _secrets(tmp_path, token="b" * 40)
    r = subprocess.run(
        [sys.executable, "-m", "paper_trading.cli", "--secrets", str(sp),
         "security", "rotate-token", "--json"],
        capture_output=True, text=True, cwd=str(ROOT),
        env={**os.environ, "PYTHONPATH": str(ROOT)})
    assert r.returncode == 0, r.stderr
    d = json.loads(r.stdout[r.stdout.index("{"):])
    tok = d["data"]["token"]
    assert tok and tok != "b" * 40
    assert load_secrets(str(sp))["admin_token"] == tok


def test_audit_fails_on_short_token_and_inline_key(tmp_path):
    sp = _secrets(tmp_path, token="short", key="")
    (tmp_path / "config.yaml").write_text(
        "llm:\n  api_key: sk-inline\n", encoding="utf-8")
    out = audit(tmp_path, secrets_path=str(sp))
    assert out["ok"] is False
    checks = {c["id"]: c for c in out["checks"]}
    assert checks["admin-token"]["ok"] is False
    assert checks["config-no-secrets"]["ok"] is False
    assert out["summary"]["fail"] >= 2
