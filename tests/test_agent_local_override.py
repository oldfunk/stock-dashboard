"""agent.local.yaml：实例级策略/频率覆盖（不改代码、不动默认 config）。"""
from __future__ import annotations

from paper_trading.utils.config import load_config


def test_agent_local_override_merges(tmp_path):
    (tmp_path / "config.yaml").write_text(
        "agent:\n  max_orders_per_run: 2\n  rebalance_enabled: false\n",
        encoding="utf-8")
    (tmp_path / "agent.local.yaml").write_text(
        "agent:\n  rebalance_enabled: true\n  min_holding_days: 5\n",
        encoding="utf-8")
    cfg = load_config(tmp_path / "config.yaml")
    a = cfg["agent"]
    assert a["max_orders_per_run"] == 2       # 默认保留
    assert a["rebalance_enabled"] is True     # 本机覆盖
    assert a["min_holding_days"] == 5


def test_agent_local_top_level_shape_and_absent(tmp_path):
    (tmp_path / "config.yaml").write_text(
        "agent:\n  rebalance_enabled: false\n", encoding="utf-8")
    cfg = load_config(tmp_path / "config.yaml")
    assert cfg["agent"]["rebalance_enabled"] is False
    (tmp_path / "agent.local.yaml").write_text(
        "rebalance_enabled: true\n", encoding="utf-8")
    cfg2 = load_config(tmp_path / "config.yaml")
    assert cfg2["agent"]["rebalance_enabled"] is True
