"""G1 探针：rqalpha 多日回测能否读本地 raw 数据（**隔离验证，不接生产**）。

用法（生产机 rq-engine venv）：
    cd /home/nec/paper-trading
    /home/nec/venvs/rq-engine/bin/python tools/rqalpha_backtest_probe.py \
      --symbol 000858 --start 2026-11-03 --end 2026-11-27 \
      --db data.db --bundle /home/nec/.rqalpha/bundle --json

目标不是收益，而是回答：
1. PaperDataSource + RawDayBarStore 能否喂多日回测；
2. 框架是否真的产生成交/费用/期末持仓；
3. 若失败，错误是否有明确归因（数据/配置/API）。

不写账本、不写生产状态；evidence 落临时目录。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _emit(obj: dict) -> None:
    """rqalpha 会接管 print()（user_print 依赖 Environment）；用 os.write 脱钩。"""
    os.write(1, (json.dumps(obj, ensure_ascii=False, indent=1) + "\n").encode())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", required=True)
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--db", default="data.db")
    ap.add_argument("--bundle", default="/home/nec/.rqalpha/bundle")
    ap.add_argument("--cash", type=float, default=100000.0)
    ap.add_argument("--matching", default="next_bar",
                    choices=["next_bar", "current_bar"])
    ap.add_argument("--run-type", default="p", choices=["p", "b"],
                    dest="run_type")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    try:
        import rqalpha  # noqa: F401
        from rqalpha import run_func
        from rqalpha.api import order_shares
    except ImportError as exc:
        _emit({"ok": False, "stage": "import",
               "error": f"rqalpha 不可用：{exc}"})
        return 3

    from paper_trading.integration.rq_engine.runner import build_config, _register_mod
    from paper_trading.integration.rq_engine.store import to_order_book_id
    from paper_trading.utils.config import load_config

    _register_mod()
    order_id = to_order_book_id(args.symbol)
    tcfg = load_config("config.yaml")["trading_config"]
    tmp = Path(tempfile.mkdtemp(prefix="pt-rq-probe-"))
    cfg = build_config(
        today=args.end, data_db=args.db, bundle=args.bundle,
        symbols=[args.symbol], init_cash=args.cash,
        state_dir="", evidence=str(tmp / "evidence.json"),
        require_bands=True, require_today_reference=False,
        ledger=False, frequency="1d", fee=tcfg,
    )
    cfg["base"]["start_date"] = args.start
    cfg["base"]["end_date"] = args.end
    cfg["base"]["run_type"] = args.run_type
    # 多日回测：关掉单日会话的持久化/证据副作用；只验证数据与成交。
    cfg["base"]["persist"] = False
    cfg["mod"]["ptpaper"]["today"] = args.end
    cfg["mod"]["ptpaper"]["state_dir"] = ""
    cfg["mod"]["ptpaper"]["ledger"] = False
    cfg["mod"]["ptpaper"]["evidence"] = str(tmp / "evidence-probe.json")
    cfg["mod"]["sys_simulation"]["matching_type"] = args.matching
    # 探针只跑框架撮合，不启用 analyser（bundle 基准可能落后）
    cfg["mod"]["sys_analyser"]["enabled"] = False

    def init(context):
        context.day = 0

    def handle_bar(context, bar_dict):
        context.day += 1
        if context.day == 1:
            # 首根 bar 收盘后按下一根开盘成交（框架 T+1 语义）
            order_shares(order_id, 100)

    try:
        result = run_func(config=cfg, init=init, handle_bar=handle_bar)
    except BaseException as exc:                 # noqa: BLE001
        _emit({"ok": False, "stage": "run_func",
               "error": f"{type(exc).__name__}: {exc}",
               "evidence": str(tmp)})
        return 1

    out = {"ok": True, "symbol": args.symbol, "start": args.start,
           "end": args.end, "cash": args.cash,
           "evidence_dir": str(tmp)}
    try:
        out["result_keys"] = sorted(result.keys()) if isinstance(result, dict) else []
        accounts = (result or {}).get("sys_accounts") if isinstance(result, dict) else None
        if isinstance(accounts, dict):
            out["account_keys"] = sorted(accounts.keys())
            account = accounts.get("STOCK")
            if isinstance(account, dict):
                out["account"] = {k: account.get(k) for k in
                                  ("cash", "total_value", "market_value",
                                   "transaction_cost") if k in account}
    except Exception:                            # noqa: BLE001
        out["account"] = None
    ev = Path(cfg["mod"]["ptpaper"]["evidence"])
    if ev.exists():
        try:
            e = json.loads(ev.read_text(encoding="utf-8"))
            out["trades"] = e.get("trades")
            out["event_counts"] = e.get("event_counts")
        except (OSError, ValueError):
            pass
    _emit(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
