"""Phase L 引擎边界审计：默认值必须 rqalpha，未知引擎 fail-closed。"""
from __future__ import annotations

import importlib.util
import inspect
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load_audit():
    spec = importlib.util.spec_from_file_location(
        "legacy_boundary_audit", ROOT / "scripts" / "legacy_boundary_audit.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_legacy_boundary_audit_strict_ok():
    mod = _load_audit()
    out = mod.audit(ROOT)
    assert out["strict_ok"], out["strict_checks"]
    assert out["optimize_defaults"] == {
        "_evaluate": "rqalpha", "grid_search": "rqalpha", "walk_forward": "rqalpha"}
    # 审计输出必须明确列出 submit_order 现有点（不隐藏旧入口）
    assert out["legacy_boundary"]["submit_order_call_sites"]


def test_optimize_public_defaults_are_rqalpha():
    from paper_trading.engine import optimize

    assert inspect.signature(optimize.grid_search).parameters["engine"].default == "rqalpha"
    assert inspect.signature(optimize.walk_forward).parameters["engine"].default == "rqalpha"


def test_optimize_unknown_engine_fails_closed():
    from paper_trading.engine.backtest import FeeModel
    from paper_trading.engine.optimize import _evaluate

    with pytest.raises(ValueError, match="只能"):
        _evaluate({"rules": []}, [], {}, [], FeeModel(), 100000.0, 0.0, None,
                  engine="bogus")
