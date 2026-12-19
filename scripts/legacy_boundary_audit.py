#!/usr/bin/env python3
"""Legacy 边界只读审计（2026-12-19）。

目标：让"现在还有哪些自研 legacy 入口"始终可见，不靠记忆，也不搞一刀切删除。
- 检查默认配置/内部函数默认引擎是否已经全部指向 rqalpha；
- 列出 legacy Backtester / `engine="legacy"` / `submit_order` 的现存调用点；
- `--strict`：默认值不是 rqalpha（或未知值 fail-closed 失守）时退出码 1。

只读：不导入交易数据库、不改文件、不下单。
"""
from __future__ import annotations

import argparse
import inspect
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _scan_pattern(py_files: list[Path], pattern: str) -> list[dict]:
    out = []
    rx = re.compile(pattern)
    for p in py_files:
        try:
            for i, line in enumerate(p.read_text(encoding="utf-8",
                                                   errors="replace").splitlines(),
                                      1):
                if rx.search(line):
                    out.append({"file": str(p.relative_to(ROOT)).replace("\\", "/"),
                                "line": i, "code": line.strip()[:180]})
        except OSError:
            continue
    return out


def audit(root: Path = ROOT) -> dict:
    root = Path(root).resolve()
    from paper_trading.engine.config import DEFAULTS
    from paper_trading.engine import optimize

    optimize_defaults = {}
    for name in ("_evaluate", "grid_search", "walk_forward"):
        fn = getattr(optimize, name, None)
        if fn is None:
            continue
        sig = inspect.signature(fn)
        optimize_defaults[name] = (sig.parameters["engine"].default
                                   if "engine" in sig.parameters else None)

    yaml_engine = {}
    cfg_path = root / "config.yaml"
    if cfg_path.exists():
        try:
            import yaml  # type: ignore

            raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
            yaml_engine = dict((raw.get("engine") or {}))
        except Exception as exc:                     # noqa: BLE001
            yaml_engine = {"_error": f"{type(exc).__name__}: {exc}"}

    py_files = sorted(p for p in (root / "paper_trading").rglob("*.py")
                      if "__pycache__" not in p.parts)
    submit_sites = _scan_pattern(py_files, r"\.submit_order\(")
    legacy_engine_sites = _scan_pattern(py_files, r"engine\s*=\s*['\"]legacy['\"]")
    backtester_sites = _scan_pattern(py_files, r"(?<!Rq)\bBacktester\(")

    strict_checks = {
        "defaults_executor_rqalpha": DEFAULTS.get("executor") == "rqalpha",
        "defaults_backtest_engine_rqalpha": DEFAULTS.get("backtest_engine") == "rqalpha",
        "config_yaml_executor_rqalpha": yaml_engine.get("executor") == "rqalpha",
        "config_yaml_backtest_engine_rqalpha":
            yaml_engine.get("backtest_engine") == "rqalpha",
        "optimize_defaults_rqalpha": bool(optimize_defaults) and all(
            str(v).lower() == "rqalpha" for v in optimize_defaults.values()),
    }
    return {
        "root": str(root),
        "defaults": {k: DEFAULTS.get(k) for k in
                     ("executor", "backtest_engine", "enabled")},
        "config_yaml_engine": {k: yaml_engine.get(k) for k in
                               ("executor", "backtest_engine", "enabled")},
        "optimize_defaults": optimize_defaults,
        "strict_checks": strict_checks,
        "strict_ok": all(strict_checks.values()),
        "legacy_boundary": {
            "submit_order_call_sites": submit_sites,
            "legacy_engine_param_sites": legacy_engine_sites,
            "backtester_call_sites": backtester_sites,
            "note": ("legacy 现存调用点仅允许出现在显式回滚分支/旧测试；"
                     "Phase L3 回滚窗口后删除"),
        },
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--strict", action="store_true",
                    help="默认值不是 rqalpha 时退出码 1")
    args = ap.parse_args()
    out = audit(Path(args.root))
    print(json.dumps(out, ensure_ascii=False, indent=2))
    if args.strict and not out["strict_ok"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
