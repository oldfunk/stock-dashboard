"""rqalpha 回测 worker：在 rq-engine venv 里跑一次 backtest/optimize，JSON 进出。

主 venv（dashboard/CLI）不装 rqalpha；`rq_client` 在 import 不到 rqalpha 时
用 `PT_RQ_PYTHON`（默认 /home/nec/venvs/rq-engine/bin/python）启动本 worker。
worker 不碰网络/账本，只读传入的 bars。
"""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict
from datetime import datetime

from paper_trading.engine.backtest import Backtester, FeeModel, round_bars
from paper_trading.engine.rq_backtest import RqBacktester
from paper_trading.models import Bar, TradingConfig


def _bars(raw: dict) -> dict:
    out = {}
    for sym, rows in (raw or {}).items():
        bars = []
        for r in rows:
            bars.append(Bar(
                symbol=sym,
                timestamp=datetime.fromisoformat(str(r["timestamp"])),
                open=float(r["open"]), high=float(r["high"]),
                low=float(r["low"]), close=float(r["close"]),
                volume=int(r.get("volume") or 0),
                turn=float(r.get("turn") or 0.0),
                amount=(float(r["amount"]) if r.get("amount") is not None
                        else None),
                adjust=r.get("adjust")))
        out[sym] = bars
    return round_bars(out)


def _minutes(raw) -> dict:
    out = {}
    for item in raw or []:
        try:
            key = (str(item["symbol"]), str(item["day"]))
            out[key] = [tuple(r) for r in (item.get("rows") or [])]
        except (KeyError, TypeError, ValueError):
            continue
    return out


def main() -> int:
    saved = os.dup(1)
    os.dup2(2, 1)          # rqalpha 日志别污染 JSON stdout
    try:
        req = json.load(sys.stdin)
        fee_cfg = TradingConfig(**req["fee_cfg"])
        fee = FeeModel.from_trading_config(fee_cfg)
        bars = _bars(req.get("bars") or {})
        minutes = _minutes(req.get("minutes_by_day"))
        days = list(req.get("days") or [])
        mode = str(req.get("mode") or "backtest")
        common = dict(
            fee=fee, fee_cfg=fee_cfg, risk=req.get("risk"),
            slippage_pct=float(req.get("slippage_pct") or 0.0),
            slippage_fixed=float(req.get("slippage_fixed") or 0.0),
            data_db=str(req.get("data_db") or "data.db"),
            bundle=req.get("bundle"))
        if mode == "backtest":
            res = RqBacktester(req["cfg"], **common).run(
                bars, days, initial_cash=float(req.get("initial_cash") or 100000),
                minutes_by_day=minutes or None)
            out = {"ok": True, "result": asdict(res)}
        elif mode in ("optimize", "walkforward"):
            from paper_trading.engine.optimize import grid_search, walk_forward

            fn = grid_search if mode == "optimize" else walk_forward
            kwargs = dict(
                value=float(req.get("value") or 10000.0),
                initial_cash=float(req.get("cash") or 100000.0),
                top=int(req.get("top") or 10),
                slippage_fixed=float(req.get("slippage_fixed") or 0.0),
                risk=req.get("risk"), minutes_by_day=minutes or None,
                engine="rqalpha", data_db=str(req.get("data_db") or "data.db"),
                bundle=req.get("bundle"), fee_cfg=fee_cfg)
            if mode == "walkforward":
                kwargs["split"] = float(req.get("split") or 0.6)
            out = {"ok": True, "result": fn(
                req["cfg"], bars, days, req["grid"], list(req.get("symbols") or []),
                fee=fee, **kwargs)}
        else:
            out = {"ok": False, "error": f"未知 mode {mode}"}
    except BaseException as exc:                 # noqa: BLE001
        out = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    finally:
        os.dup2(saved, 1)
        os.close(saved)
    sys.stdout.write(json.dumps(out, ensure_ascii=False, default=str))
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
