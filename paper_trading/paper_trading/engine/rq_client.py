"""rqalpha 回测客户端：主 venv 不装 rqalpha 时，自动切 rq-engine worker。"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from dataclasses import asdict, fields
from pathlib import Path
from typing import Optional

from paper_trading.engine.backtest import BacktestResult, FeeModel
from paper_trading.models import Bar, TradingConfig

ROOT = Path(__file__).resolve().parents[2]


def _rq_python() -> str:
    return (os.environ.get("PT_RQ_PYTHON")
            or "/home/nec/venvs/rq-engine/bin/python")


def _has_rqalpha() -> bool:
    try:
        return importlib.util.find_spec("rqalpha") is not None
    except (ImportError, ValueError):
        return False


def _bars_json(bars_by_sym: dict[str, list]) -> dict:
    out = {}
    for sym, bars in (bars_by_sym or {}).items():
        rows = []
        for b in bars:
            rows.append({
                "timestamp": b.timestamp.isoformat(),
                "open": b.open, "high": b.high, "low": b.low,
                "close": b.close, "volume": b.volume,
                "turn": getattr(b, "turn", 0.0),
                "amount": getattr(b, "amount", None),
                "adjust": getattr(b, "adjust", None)})
        out[sym] = rows
    return out


def _minutes_json(minutes_by_day: Optional[dict]) -> list:
    """{(sym, day): [(ts,o,h,l,c,v,a)...]} → JSON 可传的列表。"""
    out = []
    for (sym, day), rows in (minutes_by_day or {}).items():
        out.append({"symbol": str(sym), "day": str(day),
                    "rows": [list(r) for r in rows]})
    return out


def _worker_timeout() -> float:
    """rq worker 超时（秒）。研究类重负载可用 PT_RQ_WORKER_TIMEOUT 放大；
    交易 tick 不应依赖放大值。默认 600s。"""
    try:
        return max(30.0, float(os.environ.get("PT_RQ_WORKER_TIMEOUT") or 600))
    except (TypeError, ValueError):
        return 600.0


def _worker(req: dict) -> dict:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    p = subprocess.run(
        [_rq_python(), "-m", "paper_trading.engine.rq_worker"],
        input=json.dumps(req, ensure_ascii=False),
        text=True, capture_output=True, env=env,
        timeout=_worker_timeout())
    if p.returncode != 0:
        raise RuntimeError(
            f"rq worker 失败（rc={p.returncode}）："
            f"{(p.stderr or p.stdout or '')[-800:]}")
    try:
        out = json.loads(p.stdout)
    except ValueError as exc:
        raise RuntimeError(f"rq worker 输出非 JSON：{p.stdout[:500]}") from exc
    if not out.get("ok"):
        raise RuntimeError(out.get("error") or "rq worker 失败")
    return out["result"]


def _result(data: dict) -> BacktestResult:
    allowed = {f.name for f in fields(BacktestResult)}
    return BacktestResult(**{k: v for k, v in data.items() if k in allowed})


def run_backtest(cfg: dict, bars_by_sym: dict[str, list], days: list[str], *,
                 initial_cash: float = 100000.0,
                 fee: Optional[FeeModel] = None,
                 fee_cfg: Optional[TradingConfig] = None,
                 risk: Optional[dict] = None,
                 slippage_pct: float = 0.0,
                 slippage_fixed: float = 0.01,
                 data_db: str = "data.db",
                 bundle: Optional[str] = None,
                 minutes_by_day: Optional[dict] = None) -> BacktestResult:
    if _has_rqalpha():
        from paper_trading.engine.rq_backtest import RqBacktester

        return RqBacktester(
            cfg, fee=fee, fee_cfg=fee_cfg, risk=risk,
            slippage_pct=slippage_pct, slippage_fixed=slippage_fixed,
            data_db=data_db, bundle=bundle).run(
                bars_by_sym, days, initial_cash=initial_cash,
                minutes_by_day=minutes_by_day)
    tcfg = fee_cfg or TradingConfig()
    req = {
        "mode": "backtest", "cfg": cfg, "bars": _bars_json(bars_by_sym),
        "days": days, "initial_cash": initial_cash,
        "fee_cfg": asdict(tcfg), "risk": risk,
        "slippage_pct": slippage_pct, "slippage_fixed": slippage_fixed,
        "data_db": data_db, "bundle": bundle,
        "minutes_by_day": _minutes_json(minutes_by_day)}
    return _result(_worker(req))


def run_optimize(mode: str, cfg: dict, bars_by_sym: dict[str, list],
                 days: list[str], grid: str, symbols: list[str], *,
                 value: float = 10000.0, cash: float = 100000.0,
                 top: int = 10, split: float = 0.6,
                 fee: Optional[FeeModel] = None,
                 fee_cfg: Optional[TradingConfig] = None,
                 risk: Optional[dict] = None,
                 slippage_fixed: float = 0.01,
                 data_db: str = "data.db",
                 bundle: Optional[str] = None,
                 minutes_by_day: Optional[dict] = None) -> dict:
    if _has_rqalpha():
        from paper_trading.engine.optimize import grid_search, walk_forward

        fn = grid_search if mode == "optimize" else walk_forward
        kwargs = dict(value=value, initial_cash=cash, top=top,
                      slippage_fixed=slippage_fixed, risk=risk,
                      minutes_by_day=minutes_by_day, engine="rqalpha",
                      data_db=data_db, bundle=bundle, fee_cfg=fee_cfg)
        if mode == "walkforward":
            kwargs["split"] = split
        return fn(cfg, bars_by_sym, days, grid, symbols, **kwargs)
    tcfg = fee_cfg or TradingConfig()
    req = {
        "mode": mode, "cfg": cfg, "bars": _bars_json(bars_by_sym),
        "days": days, "grid": grid, "symbols": symbols,
        "value": value, "cash": cash, "top": top, "split": split,
        "fee_cfg": asdict(tcfg), "risk": risk,
        "slippage_fixed": slippage_fixed,
        "data_db": data_db, "bundle": bundle,
        "minutes_by_day": _minutes_json(minutes_by_day)}
    return _worker(req)
