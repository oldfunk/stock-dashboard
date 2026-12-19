"""verify-instance.sh：空仓实例不应因 minute_bars=0 假红（2026-12-16）。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_verify_instance_skips_minute_check_when_no_positions():
    s = (ROOT / "deploy" / "verify-instance.sh").read_text(encoding="utf-8")
    assert "SELECT COUNT(*) FROM positions WHERE total_volume>0" in s
    assert "当前无持仓，跳过分钟线检查" in s


def test_verify_instance_requires_rq_tick_for_rqalpha():
    """executor=rqalpha 的实例必须有指向本实例根目录的 rq tick cron。"""
    s = (ROOT / "deploy" / "verify-instance.sh").read_text(encoding="utf-8")
    assert "engine.executor=" in s
    assert "grep -F \"cd $ROOT\" | grep -q 'rq tick'" in s
    assert "缺少本实例 rq tick" in s
    assert "executor=legacy（显式回滚底座）" in s


def test_install_instance_cron_installs_rq_tick_by_default():
    s = (ROOT / "deploy" / "install-instance-cron.sh").read_text(encoding="utf-8")
    assert "RQ_TICK=${RQ_TICK:-1}" in s
    assert "RQ_LINE=" in s and "rq tick --json" in s
    assert "RQ_PYTHON" in s
