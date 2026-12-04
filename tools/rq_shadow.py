"""P4：生产影子回测（只读）——同一份 raw 日线/规则，legacy vs rqalpha。

不写账本、不写策略状态；报告落 `<root>/var/shadow/`（只读审计）。
用法（生产机 rq-engine venv）：
    /home/nec/venvs/rq-engine/bin/python tools/rq_shadow.py \
      --root /home/nec/paper-trading --days 60 --json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _emit(obj: dict) -> None:
    os.write(1, (json.dumps(obj, ensure_ascii=False, indent=1) + "\n").encode())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="/home/nec/paper-trading")
    ap.add_argument("--days", type=int, default=60)
    ap.add_argument("--end", default=None, help="影子数据截止日（默认最新）")
    ap.add_argument("--bundle", default="/home/nec/.rqalpha/bundle")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-write", action="store_true")
    args = ap.parse_args()

    root = Path(args.root)
    from paper_trading.data.db_manager import DataDBManager
    from paper_trading.engine.backtest import Backtester, FeeModel
    from paper_trading.engine.config import load_engine_config, validate
    from paper_trading.engine.parity import compare_backtests
    from paper_trading.engine.rq_backtest import RqBacktester
    from paper_trading.utils.config import load_config

    full = load_config(str(root / "config.yaml"))
    tcfg = full["trading_config"]
    fee = FeeModel.from_trading_config(tcfg)
    risk = full.get("risk")
    cfg = load_engine_config(str(root / "config.yaml"), root=root)
    ok_cfg, msg = validate(cfg)
    if not ok_cfg:
        _emit({"ok": False, "error": f"规则配置非法：{msg}"})
        return 2

    syms = set()
    for r in cfg.get("rules") or []:
        syms |= {str(s) for s in (r.get("symbols")
                                  or [r.get("symbol")] or []) if s}
    if not syms:
        syms |= {str(s) for s in (full.get("stock_pool") or [])}
    syms = sorted(syms)
    if not syms:
        _emit({"ok": False, "error": "规则与 stock_pool 都没有标的"})
        return 2

    db = DataDBManager(str(root / "data.db"))
    from paper_trading.data.source import BarSource

    src = BarSource(db, source=str((full.get("data") or {})
                                   .get("daily_source") or "auto"))
    bars_by_sym = {}
    latest = None
    for s in syms:
        bars = src.get_bars(s, limit=args.days + 40)
        if args.end:
            bars = [b for b in bars
                    if b.timestamp.date().isoformat() <= args.end]
        if not bars:
            continue
        bars_by_sym[s] = bars
        last = bars[-1].timestamp.date().isoformat()
        latest = last if latest is None else max(latest, last)
    if not bars_by_sym:
        _emit({"ok": False, "error": "日线为空"})
        return 3
    days = sorted({b.timestamp.date().isoformat()
                   for bars in bars_by_sym.values() for b in bars
                   if b.timestamp.date().isoformat() <= (latest or "")})[-args.days:]
    if len(days) < 2:
        _emit({"ok": False, "error": f"影子样本太短：{len(days)} 天"})
        return 3

    legacy = Backtester(
        cfg, fee=fee, slippage_pct=0.0,
        slippage_fixed=float(tcfg.slippage_fixed), risk=risk).run(
            bars_by_sym, days, initial_cash=100000.0)
    _saved_stdout = os.dup(1)
    os.dup2(2, 1)          # rqalpha/system_log 会写 stdout，别污染 --json
    try:
        rq = RqBacktester(
            cfg, fee=fee, fee_cfg=tcfg, slippage_pct=0.0,
            slippage_fixed=float(tcfg.slippage_fixed), risk=risk,
            data_db=str(root / "data.db"), bundle=args.bundle).run(
                bars_by_sym, days, initial_cash=100000.0)
    finally:
        os.dup2(_saved_stdout, 1)
        os.close(_saved_stdout)
    diff = compare_backtests(legacy, rq, initial_cash=100000.0)
    out = {
        "ok": bool(diff["ok"]),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "root": str(root), "days": len(days),
        "range": [days[0], days[-1]],
        "symbols": sorted(bars_by_sym),
        "legacy": {"trades": len(legacy.trades),
                   "final_equity": round(legacy.final_equity, 2),
                   "fees": legacy.total_fees},
        "rqalpha": {"trades": len(rq.trades),
                    "final_equity": round(rq.final_equity, 2),
                    "fees": rq.total_fees},
        "diff": diff,
    }
    if not args.no_write:
        d = root / "var" / "shadow"
        try:
            d.mkdir(parents=True, exist_ok=True)
            p = d / f"rqalpha-{datetime.now():%Y%m%d-%H%M%S}.json"
            p.write_text(json.dumps(out, ensure_ascii=False, indent=1),
                         encoding="utf-8")
            out["report"] = str(p)
        except OSError as exc:
            out["report_error"] = f"{type(exc).__name__}: {exc}"
    _emit(out)
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
