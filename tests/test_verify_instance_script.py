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


def test_verify_instance_executor_block_runs_in_bash(tmp_path):
    """EXECUTOR 判断块必须真能在 bash 命令替换里跑出 rqalpha/legacy（防 heredoc 解析坑）。

    只导入 `engine.config`（不经过 rq_engine/__init__.py 的 numpy 依赖）：
    :8081 vendor 根没有 venv，verify-instance 会落到系统 python3。
    """
    import os
    import shutil
    import subprocess

    bash = shutil.which("bash")
    if not bash or os.name == "nt":
        import pytest

        pytest.skip("POSIX bash/python path semantics not available on Windows")
    s = (ROOT / "deploy" / "verify-instance.sh").read_text(encoding="utf-8")
    block = s.split("# EXECUTOR_BEGIN", 1)[1].split("# EXECUTOR_END", 1)[0]
    env = {**__import__("os").environ, "PYTHONPATH": str(ROOT)}
    for name, text, want in (
        ("rqalpha", "engine:\n", "rqalpha"),
        ("legacy", "engine:\n  executor: legacy\n", "legacy"),
    ):
        root = tmp_path / name
        root.mkdir()
        (root / "config.yaml").write_text(text, encoding="utf-8")
        cmd = (f'ROOT="{root}"; PY="{__import__("sys").executable}"; '
               f'{block}\nprintf "%s" "$EXECUTOR"')
        r = subprocess.run([bash, "-c", cmd], capture_output=True, text=True,
                           encoding="utf-8", env=env, timeout=30)
        assert r.returncode == 0, r.stderr
        assert r.stdout.strip().endswith(want), r.stdout + r.stderr


def test_install_instance_cron_installs_rq_tick_by_default():
    s = (ROOT / "deploy" / "install-instance-cron.sh").read_text(encoding="utf-8")
    assert "RQ_TICK=${RQ_TICK:-1}" in s
    assert "RQ_LINE=" in s and "rq tick --json" in s
    assert "RQ_PYTHON" in s
    # v0.12.51：rqalpha 需要全池 raw（只采持仓会让 raw_gate 红）
    assert "RAW_TICK=${RAW_TICK:-1}" in s
    assert "RAW_LINE=" in s and "data fetch-raw" in s and "stock_pool" in s
