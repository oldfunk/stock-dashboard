"""G1-2 探针：rqalpha 日线能否用 `open_auction` 模拟「T 收盘信号 → T+1 开盘成交」。

背景（rqalpha 6.4.2 源码事实）：
- `rqalpha_mod_sys_simulation/mod.py:59-62` 在 `frequency=1d` 时把
  `matching_type=next_bar` 强制改成 `current_bar`；
- 因此 `handle_bar` 里下的单只能在**信号日收盘**成交，和自研 `Backtester`
  的「T 收盘 → T+1 开盘」不同口径。

本探针验证策略层绕法（不改框架）：
- `defer`：`handle_bar` 只记信号，下一交易日 `open_auction` 再下单；
- `immediate`：`handle_bar` 当根下单（对照组，应成交在信号日收盘）。
- `open_auction` 阶段下的单会进入 `_open_auction_orders`，BAR 事件用
  `open_auction=True` 撮合，成交价取 `get_open_auction_bar().open`（T+1 开盘）。

只读、隔离：不写账本、不写生产状态；evidence 落临时目录。

用法（生产机 rq-engine venv）：
    cd <仓库>
    /home/nec/venvs/rq-engine/bin/python tools/rqalpha_t1_probe.py \
      --symbol 000858 --start 2026-11-03 --end 2026-11-27 \
      --db data.db --bundle /home/nec/.rqalpha/bundle --mode defer --json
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
    """rqalpha 会接管 print()；用 os.write 脱钩。"""
    os.write(1, (json.dumps(obj, ensure_ascii=False, indent=1) + "\n").encode())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", required=True)
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--db", default="data.db")
    ap.add_argument("--bundle", default="/home/nec/.rqalpha/bundle")
    ap.add_argument("--cash", type=float, default=100000.0)
    ap.add_argument("--mode", default="defer",
                    choices=["defer", "immediate"])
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
    tmp = Path(tempfile.mkdtemp(prefix=f"pt-rq-t1-{args.mode}-"))
    ev_path = str(tmp / "evidence.json")
    cfg = build_config(
        today=args.end, data_db=args.db, bundle=args.bundle,
        symbols=[args.symbol], init_cash=args.cash,
        state_dir="", evidence=ev_path,
        require_bands=True, require_today_reference=False,
        ledger=False, frequency="1d", fee=tcfg,
    )
    cfg["base"]["start_date"] = args.start
    cfg["base"]["end_date"] = args.end
    cfg["base"]["run_type"] = "p"
    cfg["base"]["persist"] = False
    cfg["mod"]["ptpaper"]["today"] = args.end
    cfg["mod"]["ptpaper"]["state_dir"] = ""
    cfg["mod"]["ptpaper"]["ledger"] = False
    cfg["mod"]["ptpaper"]["evidence"] = ev_path
    # 日线会被框架强制成 current_bar；这里显式写清楚，避免误以为 next_bar 生效。
    cfg["mod"]["sys_simulation"]["matching_type"] = "current_bar"
    cfg["mod"]["sys_analyser"]["enabled"] = False

    state = {"signal": None, "order": None, "auction_open": None}

    def init(context):
        context._t1_state = state

    def handle_bar(context, bar_dict):
        if state["signal"] is not None:
            return
        bar = bar_dict[order_id]
        state["signal"] = {"day": str(context.now.date()),
                           "close": round(float(bar.close), 4)}
        if args.mode == "immediate":
            state["order"] = {"day": str(context.now.date())}
            order_shares(order_id, 100)

    def open_auction(context, bar_dict):
        # 只在收到信号后的下一个交易日开盘下单；当天开盘时 signal 仍为空。
        if args.mode != "defer" or state["signal"] is None or state["order"]:
            return
        bar = bar_dict[order_id]
        state["auction_open"] = round(float(bar.open), 4)
        state["order"] = {"day": str(context.now.date())}
        order_shares(order_id, 100)

    try:
        result = run_func(config=cfg, init=init, handle_bar=handle_bar,
                          open_auction=open_auction)
    except BaseException as exc:                 # noqa: BLE001
        _emit({"ok": False, "stage": "run_func",
               "error": f"{type(exc).__name__}: {exc}",
               "evidence_dir": str(tmp)})
        return 1

    trades: list[dict] = []
    event_counts = None
    if Path(ev_path).exists():
        try:
            e = json.loads(Path(ev_path).read_text(encoding="utf-8"))
            trades = e.get("trades") or []
            event_counts = e.get("event_counts")
        except (OSError, ValueError):
            pass

    signal = state["signal"]
    order = state["order"]
    trade = trades[0] if trades else None
    checks = {}
    if signal and order and trade:
        checks["trade_day_is_order_day"] = str(trade["datetime"])[:10] == order["day"]
        checks["order_day_after_signal"] = order["day"] > signal["day"]
        if state["auction_open"] is not None:
            # 买入滑点：固定 0.01 或百分比，取配置上限做宽松校验
            slip_fixed = float(getattr(tcfg, "slippage_fixed", 0.0) or 0.0)
            slip_pct = float(getattr(tcfg, "slippage_pct", 0.0) or 0.0)
            slip = max(slip_fixed, float(state["auction_open"]) * slip_pct)
            checks["fill_near_auction_open"] = (
                abs(float(trade["price"]) - state["auction_open"]) <= slip + 0.02)
    _emit({
        "ok": True,
        "mode": args.mode,
        "symbol": args.symbol,
        "start": args.start,
        "end": args.end,
        "matching_type_effective": "current_bar",
        "signal": signal,
        "order": order,
        "auction_open": state["auction_open"],
        "trades": trades,
        "event_counts": event_counts,
        "checks": checks,
        "evidence_dir": str(tmp),
        "account": ((result or {}).get("sys_accounts") or {}).get("STOCK"),
    })
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
