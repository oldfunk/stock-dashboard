"""提交卫生检查：路径/密钥规则（2026-12-12）。"""
from scripts import precommit_check as p


def test_forbidden_paths():
    assert p.forbidden_reason(".env")
    assert p.forbidden_reason("secrets.local.json")
    assert p.forbidden_reason("config/local.yaml")
    assert p.forbidden_reason("deploy.local.md")
    assert p.forbidden_reason("data/db/stock_dashboard.db")
    assert p.forbidden_reason("backups/mother/x.db")
    assert p.forbidden_reason("logs/app.log")
    assert p.forbidden_reason("paper_trading/var/heartbeat.json")
    assert p.forbidden_reason("paper_trading/config.yaml.bak-20261205")


def test_allowed_paths():
    assert p.forbidden_reason(".env.example") is None
    assert p.forbidden_reason("src/models/database.py") is None
    assert p.forbidden_reason("paper_trading/paper_trading/llm/secrets.py") is None


def test_secret_patterns():
    # 不把完整假 Key 写进源码，避免被自己的 precommit 闸拦住。
    assert p.secret_hits("api_key=nvapi-" + "a" * 24)
    assert p.secret_hits("sk-" + "b" * 24)
    assert not p.secret_hits("nvapi-NEW-KEY")
    assert not p.secret_hits("sk-your-key-here")
