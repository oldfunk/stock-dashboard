"""verify-instance.sh：空仓实例不应因 minute_bars=0 假红（2026-12-16）。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_verify_instance_skips_minute_check_when_no_positions():
    s = (ROOT / "deploy" / "verify-instance.sh").read_text(encoding="utf-8")
    assert "SELECT COUNT(*) FROM positions WHERE total_volume>0" in s
    assert "当前无持仓，跳过分钟线检查" in s
