"""issue #3 启动加固：错 CWD 不建空库；配置解析失败拒绝启动。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from paper_trading.cli import TradingBridge, _guard_relative_db_paths  # noqa: E402


def test_cwd_guard_rejects_silent_empty_db(tmp_path, monkeypatch):
    root = tmp_path / "pkg"
    wrong = tmp_path / "wrong"
    root.mkdir()
    wrong.mkdir()
    (root / "data.db").write_bytes(b"x")
    monkeypatch.chdir(wrong)
    with pytest.raises(FileNotFoundError, match="拒绝静默建空库"):
        _guard_relative_db_paths("data.db", "paper_account.db", root)
    # 两边都没有：全新安装仍允许建库
    _guard_relative_db_paths("data.db", "paper_account.db", tmp_path)


def test_missing_config_is_default_with_source(tmp_path):
    b = TradingBridge(data_db=str(tmp_path / "d.db"),
                      account_db=str(tmp_path / "a.db"),
                      config_path=str(tmp_path / "missing.yaml"))
    assert b.config_source == "default"


def test_invalid_existing_config_refuses_start(tmp_path):
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text("trading: [unclosed\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="解析失败"):
        TradingBridge(data_db=str(tmp_path / "d.db"),
                      account_db=str(tmp_path / "a.db"),
                      config_path=str(cfg))


def test_valid_config_is_file_source(tmp_path):
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text("account:\n  initial_cash: 12345\n", encoding="utf-8")
    b = TradingBridge(data_db=str(tmp_path / "d.db"),
                      account_db=str(tmp_path / "a.db"),
                      config_path=str(cfg))
    assert b.config_source == "file"
    assert b.broker.config.initial_cash == 12345.0
