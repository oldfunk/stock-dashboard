"""G1 P1：自研 Backtester vs rqalpha 适配器 同日线/同规则对照。

只读、隔离：不接生产、不写账本。

用法（生产机 rq-engine venv）：
    cd /tmp/pt-g1
    /home/nec/venvs/rq-engine/bin/python tools/rq_backtest_parity.py \
      --symbol 000858 --start 2026-11-03 --end 2026-11-27 \
      --db /home/nec/paper-trading/data.db \
      --bundle /home/nec/.rqalpha/bundle --json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _emit(obj: dict) -> None:
    os.write(1, (json.dumps(obj, ensure_ascii=False, indent=1) + "\n").encode())


def _trade_key(t: dict) -> tuple:
    return (str(t.get("day")), str(t.get("symbol")), str(t.get("side")),
            int(t.get("volume") or 0))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="")
    ap.add_argument("--symbols", default="",
                    help="逗号分隔的组合标的；与 --symbol 二选一")
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--db", default="data.db")
    ap.add_argument("--bundle", default="/home/nec/.rqalpha/bundle")
    ap.add_argument("--short", type=int, default=5)
    ap.add_argument("--long", type=int, default=20)
    ap.add_argument("--value", type=float, default=10000.0)
    ap.add_argument("--cash", type=float, default=100000.0)
    ap.add_argument("--source", default="qfq", choices=["raw", "qfq"],
                    help="qfq=执行源同口径（默认）；raw=引擎原始价对照")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    syms = [s.strip() for s in (args.symbols or args.symbol or "").split(",")
            if s.strip()]
    if not syms:
        _emit({"ok": False, "error": "请给 --symbol 或 --symbols"})
        return 2

    from paper_trading.data.db_manager import DataDBManager
    from paper_trading.data.source import BarSource
    from paper_trading.engine.backtest import Backtester, FeeModel, metrics, round_bars
    from paper_trading.engine.rq_backtest import RqBacktester
    from paper_trading.utils.config import load_config

    db = DataDBManager(args.db)
    src = BarSource(db, source="auto")
    bars_by_sym = {}
    all_days = set()
    for sym in syms:
        if args.source == "raw":
            bars = db.get_raw_bars(sym, limit=400)
        else:
            bars = src.get_bars(sym, limit=400)
        bars = [b for b in bars
                if b.timestamp.date().isoformat() <= args.end]
        if bars:
            bars_by_sym[sym] = bars
            all_days |= {b.timestamp.date().isoformat() for b in bars
                         if args.start <= b.timestamp.date().isoformat() <= args.end}
    if not bars_by_sym:
        _emit({"ok": False, "error": f"{syms} 无数据"})
        return 3
    bars_by_sym = round_bars(bars_by_sym)
    days = sorted(all_days)
    if len(days) < 2:
        _emit({"ok": False, "error": f"{syms} 区间数据不足：{len(days)} 天"})
        return 3

    cfg = {
        "enabled": False, "universe": "list",
        "min_ticket_cny": 5000.0,
        "max_orders_per_day": 6,
        "max_turnover_per_day": 60000.0,
        "rules": [{
            "id": f"ma{args.short}-{args.long}",
            "type": "ma_cross",
            "symbols": syms,
            "params": {"short": args.short, "long": args.long},
            "action": {"value": args.value},
            "once": False,
        }],
    }
    full = load_config("config.yaml")
    tcfg = full["trading_config"]
    fee = FeeModel.from_trading_config(tcfg)
    risk_cfg = full.get("risk")

    legacy = Backtester(
        cfg, fee=fee, slippage_pct=0.0,
        slippage_fixed=float(tcfg.slippage_fixed),
        risk=risk_cfg).run(bars_by_sym, days, initial_cash=args.cash)
    _saved_stdout = os.dup(1)
    os.dup2(2, 1)          # rqalpha system_log 会写 stdout，别污染 JSON
    try:
        rq = RqBacktester(
            cfg, fee=fee, fee_cfg=tcfg, slippage_pct=0.0,
            slippage_fixed=float(tcfg.slippage_fixed), risk=risk_cfg,
            data_db=args.db, bundle=args.bundle,
            # 对照对象是 legacy（没有分红模型）：两边都关掉公司行为，
            # 只比撮合/费用/NAV；生产 qfq 回测同样关闭（复权价已含分红）。
            corp_actions=False).run(
                bars_by_sym, days, initial_cash=args.cash)
    finally:
        os.dup2(_saved_stdout, 1)
        os.close(_saved_stdout)

    lt = [_trade_key(t) for t in legacy.trades]
    rt = [_trade_key(t) for t in rq.trades]
    only_legacy = [k for k in lt if k not in set(rt)]
    only_rq = [k for k in rt if k not in set(lt)]
    price_mismatch = []
    for a, b in zip(legacy.trades, rq.trades):
        if _trade_key(a) == _trade_key(b):
            d = round(float(a["price"]) - float(b["price"]), 4)
            if abs(d) > 0.0001:
                price_mismatch.append({"key": _trade_key(a),
                                       "legacy": a["price"],
                                       "rqalpha": b["price"], "diff": d})
    nav_diff = 0.0
    for a, b in zip(legacy.equity_curve, rq.equity_curve):
        nav_diff = max(nav_diff, abs(float(a["equity"]) - float(b["equity"])))
    # 固定滑点在集合竞价不叠加：价格差 ≤0.01 时，NAV 允许累积到
    # “总成交股数 × 0.01”，否则 1100 股的单子会被 1 元容差误判。
    slip_tol = sum(int(t.get("volume") or 0)
                   for t in legacy.trades) * 0.01
    nav_tol = max(1.0, float(args.cash) * 0.0001, slip_tol)
    out = {
        "ok": True,
        "symbol": ",".join(syms), "start": args.start, "end": args.end,
        "days": len(days), "source": args.source,
        "legacy": {
            "final_equity": round(legacy.final_equity, 2),
            "trades": len(legacy.trades),
            "total_fees": legacy.total_fees,
            "metrics": metrics(legacy, len(days)),
            "trades_head": legacy.trades[:5],
            "signals": legacy.signals,
            "skipped": legacy.skipped[:5],
        },
        "rqalpha": {
            "final_equity": round(rq.final_equity, 2),
            "trades": len(rq.trades),
            "total_fees": rq.total_fees,
            "metrics": metrics(rq, len(days)),
            "trades_head": rq.trades[:5],
            "signals": rq.signals,
            "skipped": rq.skipped[:5],
        },
        "diff": {
            "final_equity_abs": round(abs(legacy.final_equity - rq.final_equity), 2),
            "max_nav_abs": round(nav_diff, 2),
            "nav_tolerance": round(nav_tol, 2),
            "slippage_tolerance": round(slip_tol, 2),
            "price_mismatch": price_mismatch,
            "trade_count_legacy": len(lt),
            "trade_count_rqalpha": len(rt),
            "only_legacy": only_legacy,
            "only_rqalpha": only_rq,
            "explained": ("rqalpha 集合竞价成交价=open，不再叠加固定滑点；"
                          "legacy 在 open 上 ±0.01。价格差 ≤0.01 视为已解释"),
        },
    }
    _emit(out)
    ok = (len(only_legacy) == 0 and len(only_rq) == 0
          and nav_diff <= nav_tol
          and all(abs(x["diff"]) <= 0.0101 for x in price_mismatch))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
