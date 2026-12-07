"""P1：rqalpha 日线回测适配器（自研 L1 → rqalpha）。

边界：
- **策略层仍用自研** `engine.rules.evaluate`：T 日收盘产生 pending；
- **撮合/费用/持仓/现金/T+1** 交给 rqalpha（`sys_simulation` + 费用 overlay）；
- T+1 开盘：`handle_bar` 只记信号，下一交易日 `open_auction` 下单
  （G1-2 已验证：BAR 事件按 `open_auction=True` 用日线 open 成交）。

这是 P1 的**单标的/组合对照**实现，默认不接生产；`engine.backtest_engine`
开关切到 `rqalpha` 才走这里。

注意：
- rqalpha 日线 `matching_type=next_bar` 会被强制成 `current_bar`；
  所以本适配器只用 `open_auction` 表达 T+1 开盘，`handle_bar` 不下单。
- `sys_simulation.slippage_model` 默认 `TickSizeSlippage` + `rate=fixed/0.01`
  来复现自研的固定 0.01 滑点；百分比滑点走 `PriceRatioSlippage`。
  两者同时配置时以固定滑点为准（P1 只对照现网默认 `use_slippage_pct=false`）。
"""
from __future__ import annotations

import json
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Optional

from paper_trading.broker.paper_broker import PaperBroker
from paper_trading.engine.backtest import BacktestResult, FeeModel, round_bars
from paper_trading.engine.rules import (
    INTRADAY_TYPES, PositionView, RuleContext, evaluate, size_for_value)
from paper_trading.models import Position, Signal, SignalType
from paper_trading.risk.risk_manager import RiskManager

RISK_DEFAULTS = {
    "max_single_order_value": 30000.0, "max_position_pct": 0.3,
    "max_total_position_pct": 0.95, "max_drawdown_pct": 0.2,
}


def bars_are_adjusted(bars_by_sym: dict[str, list]) -> bool:
    """bars 是否已复权（qfq/hfq）。

    复权序列已经把分红/拆股折进价格；此时再让 rqalpha 按 bundle 派发现金
    分红/拆股就是**双重计算**（实测 6 个月多出 931 元，恰好等于
    600900/000651/601318 三次分红）。原始价才需要框架派发。

    判定用 fail-safe：只有明确标注 ``adjust="raw"`` 的序列才当作未复权；
    ``None``/空标签（母库旧路径）按已复权处理——宁可少派一次分红，
    也不能在复权价上重复派发。
    """
    seen = False
    for bars in (bars_by_sym or {}).values():
        for b in bars:
            seen = True
            if str(getattr(b, "adjust", "") or "").lower() == "raw":
                return False
    return seen


class RqBacktester:
    """rqalpha 日线回测：自研规则评估 + 框架撮合。"""

    def __init__(self, cfg: dict, *, fee: Optional[FeeModel] = None,
                 fee_cfg=None, slippage_pct: float = 0.0,
                 slippage_fixed: float = 0.01,
                 risk: Optional[dict] = None,
                 data_db: str = "data.db",
                 bundle: Optional[str] = None,
                 require_bands: bool = True,
                 corp_actions: Optional[bool] = None) -> None:
        self.cfg = cfg
        self.fee = fee or FeeModel()
        self.fee_cfg = fee_cfg
        self.slippage_pct = float(slippage_pct or 0.0)
        self.slippage_fixed = float(slippage_fixed or 0.0)
        self.data_db = str(data_db)
        self.bundle = bundle or str(Path.home() / ".rqalpha" / "bundle")
        self.require_bands = bool(require_bands)
        # None=按 bars 的 adjust 标签自动判断；True/False 强制开关
        self.corp_actions = corp_actions
        self.risk = None
        self._risk_cfg = None
        if risk != {}:
            self._risk_cfg = {**RISK_DEFAULTS, **(risk or {})}
            self.risk = RiskManager(**self._risk_cfg)

        self.rules = [r for r in (cfg.get("rules") or [])
                      if isinstance(r, dict) and r.get("enabled") is not False]
        self.daily_rules = [r for r in self.rules
                            if str(r.get("type") or "") not in INTRADAY_TYPES]
        self.intraday_rules = [r for r in self.rules
                               if str(r.get("type") or "") in INTRADAY_TYPES]
        self.rule_by_id = {str(r.get("id")): r for r in self.rules}
        self.min_ticket = float(cfg.get("min_ticket_cny") or 0.0)
        self.max_orders = int(cfg.get("max_orders_per_day") or 0) or 10 ** 9
        self.max_turnover = (float(cfg.get("max_turnover_per_day") or 0.0)
                             or float("inf"))
        self.day_orders = 0
        self.day_turnover = 0.0

        self.pending: list[tuple[str, object, str]] = []
        self.order_map: dict[str, tuple[str, object]] = {}
        self.skipped: list[dict] = []
        self.equity_curve: list[dict] = []
        self.trades: list[dict] = []
        self.signals: list[dict] = []
        self.per_rule: dict[str, dict] = {}
        self.entry_day: dict[str, str] = {}
        self.peak: dict[str, float] = {}
        self.prev_close: dict[str, float] = {}
        self.fired_today: set[str] = set()
        self.fired_day = ""
        self.days: list[str] = []
        self.day_pos: dict[str, int] = {}
        self.bars_by_sym: dict[str, list] = {}
        self.bar_idx: dict[str, dict] = {}
        self.px_idx: dict[str, dict] = {}
        # 日内模式（frequency=1m）专用状态
        self.frequency = "1d"
        self._intraday_days: set[str] = set()
        self._minute_window: dict[tuple[str, str], list[tuple]] = {}
        self._minute_last: dict[tuple[str, str], datetime] = {}
        self._intraday_fired: set[tuple[str, str, str]] = set()

    # ---------- 口径工具 ----------

    def _exec_price(self, ref: float, side: str) -> float:
        px = ref + (self.slippage_fixed if side == "buy" else -self.slippage_fixed)
        if self.slippage_pct:
            px *= (1.0 + self.slippage_pct if side == "buy"
                   else 1.0 - self.slippage_pct)
        return round(px, 2)

    def _slippage_config(self) -> tuple[str, float]:
        if self.slippage_fixed > 0:
            # A 股 tick_size=0.01；rate=固定滑点/tick
            return "TickSizeSlippage", round(self.slippage_fixed / 0.01, 6)
        if self.slippage_pct > 0:
            return "PriceRatioSlippage", self.slippage_pct
        return "PriceRatioSlippage", 0.0

    def _closes_until(self, bars: list, day: str) -> list[float]:
        return [float(b.close) for b in bars
                if b.timestamp.date().isoformat() <= day]

    def _positions_for_risk(self, context) -> dict:
        out = {}
        for obid, p in context.portfolio.positions.items():
            q = int(getattr(p, "quantity", 0) or 0)
            if q <= 0:
                continue
            sym = self._sym(obid)
            out[sym] = Position(
                symbol=sym, total_volume=q,
                available_volume=int(getattr(p, "sellable", q) or 0),
                avg_cost=float(getattr(p, "avg_price", 0) or 0.0),
                last_update=datetime.now())
        return out

    @staticmethod
    def _sym(order_book_id: str) -> str:
        from paper_trading.integration.rq_engine.store import to_symbol

        return to_symbol(str(order_book_id))

    def _risk_reject(self, context, side: str, sym: str, vol: int,
                     price: float) -> str:
        if self.risk is None:
            return ""
        positions = self._positions_for_risk(context)
        prices = {}
        for obid, p in context.portfolio.positions.items():
            prices[self._sym(obid)] = float(
                getattr(p, "last_price", 0) or 0.0)
        prices[sym] = price
        sig = Signal(symbol=sym,
                     direction=SignalType.BUY if side == "buy" else SignalType.SELL,
                     volume=vol, price=price)
        ok, why = self.risk.check_signal(
            sig, price, float(context.portfolio.cash), positions,
            float(context.portfolio.total_value), prices=prices)
        return "" if ok else why

    # ---------- 规则信号 ----------

    def _rule_symbols(self, rule: dict) -> list[str]:
        syms = [str(s) for s in (rule.get("symbols")
                                 or [rule.get("symbol")] or [])]
        if not syms and str(self.cfg.get("universe") or "") == "auto":
            syms = sorted(self.bars_by_sym)
        return syms

    def _on_bar(self, context, bar_dict) -> None:
        day = context.now.date().isoformat()
        if day not in self.day_pos:
            return
        # 今日收盘/峰值（规则判定用今日定稿）
        for sym, bars in self.bars_by_sym.items():
            b = self.bar_idx.get(sym, {}).get(day)
            if not b:
                continue
            self.prev_close[sym] = float(b.close)
            self.peak[sym] = max(self.peak.get(sym, 0.0),
                                 float(b.high or b.close or 0.0))

        if day == self.days[-1]:
            return
        next_day = self.days[self.day_pos[day] + 1]
        for r in self.daily_rules:
            rid = str(r.get("id"))
            for sym in self._rule_symbols(r):
                bars = self.bars_by_sym.get(sym) or []
                closes = self._closes_until(bars, day)
                if len(closes) < 2:
                    continue
                b = self.bar_idx.get(sym, {}).get(day)
                if not b:
                    continue
                obid = self._obid(sym)
                p = context.portfolio.positions.get(obid)
                qty = int(getattr(p, "quantity", 0) or 0) if p else 0
                if qty > 0 and not self.entry_day.get(sym):
                    self.entry_day[sym] = day
                view = PositionView(
                    symbol=sym, total_volume=qty,
                    available_volume=int(getattr(p, "sellable", 0) or 0) if p else 0,
                    avg_cost=float(getattr(p, "avg_price", 0) or 0.0) if p else 0.0,
                    entry_day=self.entry_day.get(sym, ""),
                    peak_price=self.peak.get(sym, 0.0))
                ctx = RuleContext(
                    now=f"{day}T15:00:00", day=day, symbol=sym,
                    price=float(closes[-1]), prev_close=float(closes[-2]),
                    day_high=float(b.high or 0.0), day_low=float(b.low or 0.0),
                    closes=closes, position=view,
                    trading_days_held=max(0, self.day_pos[day]
                                          - self.day_pos.get(view.entry_day,
                                                             self.day_pos[day])))
                it = evaluate(r, ctx)
                if it:
                    self.pending.append((rid, it, next_day))
                    self.signals.append({
                        "day": day, "rule": rid, "symbol": sym,
                        "side": it.side, "reason": it.reason,
                        "exec_day": next_day})
                    break

    # ---------- 日内规则（frequency=1m） ----------

    @staticmethod
    def _bar_of(bar_dict, obid: str):
        try:
            return bar_dict[obid]
        except (KeyError, TypeError):
            return None

    def _rule_symbols_for(self, rule: dict) -> list[str]:
        return [str(s) for s in (rule.get("symbols")
                                 or [rule.get("symbol")] or []) if s]

    def _on_minute_bar(self, context, bar_dict) -> None:
        """5 分钟 bar 驱动：每根源 bar 只判定一次（rqalpha 按分钟发事件）。"""
        if not self.intraday_rules:
            return
        day = context.now.date().isoformat()
        if day not in self.day_pos:
            return
        for sym in sorted(self.bars_by_sym):
            bar = self._bar_of(bar_dict, self._obid(sym))
            if bar is None:
                continue
            bdt = getattr(bar, "datetime", None)
            if not isinstance(bdt, datetime):
                continue
            # 09:31–09:34 仍返回上一交易日最后一根；不是当日 bar 就不判。
            if bdt.date().isoformat() != day:
                continue
            key = (sym, day)
            last = self._minute_last.get(key)
            if last is not None and bdt <= last:
                continue          # 同一根 5 分钟 bar 在 5 个分钟事件里重复
            self._minute_last[key] = bdt
            o = float(getattr(bar, "open", 0) or 0)
            h = float(getattr(bar, "high", 0) or 0)
            l = float(getattr(bar, "low", 0) or 0)
            c = float(getattr(bar, "close", 0) or 0)
            if not all(x > 0 for x in (o, h, l, c)):
                continue
            row = (bdt.strftime("%Y-%m-%dT%H:%M"), o, h, l, c,
                   float(getattr(bar, "volume", 0) or 0),
                   float(getattr(bar, "total_turnover", 0) or 0))
            window = self._minute_window.setdefault(key, [])
            window.append(row)
            if len(window) < 2:
                continue
            self._intraday_days.add(day)
            self._eval_intraday(context, sym, day, window)

    def _eval_intraday(self, context, sym: str, day: str,
                       window: list[tuple]) -> None:
        """一根新源 bar 上的日内判定与下单（口径对齐 legacy `_replay_intraday`）。"""
        from rqalpha.api import order_shares

        price = float(window[-1][4])
        if price <= 0:
            return
        obid = self._obid(sym)
        p = context.portfolio.positions.get(obid)
        qty = int(getattr(p, "quantity", 0) or 0) if p else 0
        avail = int(getattr(p, "sellable", 0) or 0) if p else 0
        entry = self.entry_day.get(sym, "")
        if qty > 0 and not entry:
            self.entry_day[sym] = day
            entry = day
        view = PositionView(
            symbol=sym, total_volume=qty, available_volume=avail,
            avg_cost=float(getattr(p, "avg_price", 0) or 0.0) if p else 0.0,
            entry_day=entry, peak_price=self.peak.get(sym, 0.0))
        ctx = RuleContext(
            now=window[-1][0], day=day, symbol=sym, price=price,
            prev_close=float(self.prev_close.get(sym) or price),
            day_high=max(x[2] for x in window),
            day_low=min(x[3] for x in window),
            change_pct=0.0, closes=[], position=view,
            trading_days_held=max(
                0, self.day_pos[day] - self.day_pos.get(entry, self.day_pos[day])),
            minutes=window)
        for rule in self.intraday_rules:
            rid = str(rule.get("id"))
            fkey = (rid, sym, day)
            if fkey in self._intraday_fired:
                continue
            rule_syms = self._rule_symbols_for(rule)
            if not rule_syms:
                if str(self.cfg.get("universe") or "") != "auto":
                    continue
            elif sym not in rule_syms:
                continue
            it = evaluate(rule, ctx)
            if not it:
                continue
            # legacy：命中即视为“本日该规则已用掉”，即使后续风控/上限跳过。
            self._intraday_fired.add(fkey)
            exec_px = self._exec_price(price, it.side)
            act = rule.get("action") or {}
            if it.side == "buy":
                if (self.day_orders >= self.max_orders
                        or self.day_turnover >= self.max_turnover):
                    self.skipped.append({"day": day, "symbol": sym,
                                         "why": "日内上限"})
                    continue
                value = float(act.get("value") or 0) or 10000.0
                vol = size_for_value(exec_px, value)
                if vol <= 0:
                    self.skipped.append({"day": day, "symbol": sym,
                                         "why": "金额不足一手"})
                    continue
                why = self._risk_reject(context, "buy", sym, vol, exec_px)
                if why:
                    self.skipped.append({"day": day, "symbol": sym,
                                         "why": f"风控拒绝：{why}"})
                    continue
                amount = exec_px * vol
                commission, transfer = self.fee.buy_cost(amount)
                if amount + commission + transfer > float(context.portfolio.cash):
                    self.skipped.append({"day": day, "symbol": sym,
                                         "why": "现金不足"})
                    continue
                order = order_shares(obid, vol)
                signed_vol = vol
            else:
                if not p or avail <= 0:
                    self.skipped.append({"day": day, "symbol": sym,
                                         "why": "无可卖持仓（T+1 或空仓）"})
                    continue
                vol = (avail if (it.all_out or act.get("all"))
                       else min(int(act.get("volume") or 0) or avail, avail))
                vol = (vol // 100) * 100
                if vol <= 0:
                    continue
                why = self._risk_reject(context, "sell", sym, vol, exec_px)
                if why:
                    self.skipped.append({"day": day, "symbol": sym,
                                         "why": f"风控拒绝：{why}"})
                    continue
                order = order_shares(obid, -vol)
                signed_vol = -vol
            if order is None:
                self.skipped.append({"day": day, "symbol": sym,
                                     "why": "框架拒单（order=None）"})
                continue
            oid = str(getattr(order, "order_id", ""))
            if oid:
                self.order_map[oid] = (rid, it)
            self.day_orders += 1
            self.day_turnover += exec_px * abs(signed_vol)
            if it.side == "buy":
                self.peak[sym] = max(self.peak.get(sym, 0.0), exec_px)

    # ---------- T+1 开盘执行 ----------

    def _on_open_auction(self, context, bar_dict) -> None:
        from rqalpha.api import order_shares

        day = context.now.date().isoformat()
        if self.fired_day != day:
            self.fired_day = day
            self.fired_today = set()
            self.day_orders = 0
            self.day_turnover = 0.0
        for rid, it, exec_day in list(self.pending):
            if exec_day != day:
                continue
            rule = self.rule_by_id.get(rid) or {}
            sym = str(it.symbol)
            obid = self._obid(sym)
            try:
                bar = bar_dict[obid]
            except (KeyError, TypeError):
                bar = None
            if bar is None:
                self.skipped.append({"day": day, "symbol": sym,
                                     "why": "停牌/无当日K线，不成交"})
                continue
            ref = float(bar.open or 0.0)
            if ref <= 0:
                continue
            prev = float(self.prev_close.get(sym) or 0.0)
            if prev > 0:
                lim = PaperBroker.limit_pct_for(sym)
                if it.side == "buy" and ref >= prev * (1 + lim) - 0.005:
                    self.skipped.append({"day": day, "symbol": sym,
                                         "why": "开盘涨停，保守不成交"})
                    continue
                if it.side == "sell" and ref <= prev * (1 - lim) + 0.005:
                    self.skipped.append({"day": day, "symbol": sym,
                                         "why": "开盘跌停，保守不成交"})
                    continue
            price = self._exec_price(ref, it.side)
            act = rule.get("action") or {}
            if it.side == "buy":
                value = float(act.get("value") or 0) or 10000.0
                if value < self.min_ticket:
                    self.skipped.append({"day": day, "symbol": sym,
                                         "why": "低于最小下单金额"})
                    continue
                vol = size_for_value(price, value)
                if vol <= 0:
                    self.skipped.append({"day": day, "symbol": sym,
                                         "why": "金额不足一手"})
                    continue
            else:
                p = context.portfolio.positions.get(obid)
                avail = int(getattr(p, "sellable", 0) or 0) if p else 0
                if avail <= 0:
                    self.skipped.append({"day": day, "symbol": sym,
                                         "why": "无可卖持仓（T+1 或空仓）"})
                    continue
                vol = avail if (it.all_out or act.get("all")) else min(
                    int(act.get("volume") or 0) or avail, avail)
                vol = (vol // 100) * 100
                if vol <= 0:
                    continue
            if (self.day_orders >= self.max_orders
                    or self.day_turnover >= self.max_turnover):
                self.skipped.append({"day": day, "symbol": sym,
                                     "why": "日内上限"})
                continue
            why = self._risk_reject(context, it.side, sym, vol, price)
            if why:
                self.skipped.append({"day": day, "symbol": sym,
                                     "why": f"风控拒绝：{why}"})
                continue
            order = order_shares(obid, vol if it.side == "buy" else -vol)
            if order is None:
                self.skipped.append({"day": day, "symbol": sym,
                                     "why": "框架拒单（order=None）"})
                continue
            oid = str(getattr(order, "order_id", ""))
            if oid:
                self.order_map[oid] = (rid, it)
            self.day_orders += 1
            self.day_turnover += price * vol
            once = bool(rule.get("once", True))
            if once:
                self.fired_today.add(rid)
        self.pending = [p for p in self.pending if p[2] != day]

    # ---------- 收盘记账 ----------

    def _on_after_trading(self, context) -> None:
        day = context.now.date().isoformat()
        pf = context.portfolio
        cash = float(pf.cash)
        market_value = float(pf.market_value)
        if self.frequency == "1m" and self.bars_by_sym:
            # 日内模式：rqalpha 的 last_price 来自 raw 分钟 bar，而回测的日线
            # 序列可能是 qfq；估值统一按调用方日线（截至当日最后收盘）盯市，
            # 与 legacy 的 `px_last` 同口径，避免 qfq/raw 混用造成 NAV 假差。
            market_value = 0.0
            for obid, p in pf.positions.items():
                q = int(getattr(p, "quantity", 0) or 0)
                if q <= 0:
                    continue
                sym = self._sym(obid)
                closes = self._closes_until(self.bars_by_sym.get(sym) or [], day)
                px = (float(closes[-1]) if closes
                      else float(getattr(p, "last_price", 0) or 0.0))
                market_value += q * px
        self.equity_curve.append({
            "day": day,
            "cash": round(cash, 2),
            "market_value": round(market_value, 2),
            "equity": round(cash + market_value, 2),
        })
        for obid, p in pf.positions.items():
            sym = self._sym(obid)
            q = int(getattr(p, "quantity", 0) or 0)
            if q > 0:
                if not self.entry_day.get(sym):
                    self.entry_day[sym] = day
            else:
                self.entry_day.pop(sym, None)
                self.peak.pop(sym, None)

    @staticmethod
    def _obid(sym: str) -> str:
        from paper_trading.integration.rq_engine.store import to_order_book_id

        return to_order_book_id(str(sym))

    # ---------- 主入口 ----------

    def run(self, bars_by_sym: dict[str, list], days: list[str],
            initial_cash: float = 100000.0,
            minutes_by_day: Optional[dict] = None) -> BacktestResult:
        if not bars_by_sym or not days:
            return BacktestResult(initial_cash=initial_cash)
        bars_by_sym = round_bars(bars_by_sym)
        try:
            from rqalpha import run_func
        except ImportError as exc:
            raise RuntimeError(f"rqalpha 不可用：{exc}") from exc

        from paper_trading.integration.rq_engine.runner import (
            _register_mod, build_config,
        )

        self.bars_by_sym = bars_by_sym
        self.days = list(days)
        self.day_pos = {d: i for i, d in enumerate(self.days)}
        self.bar_idx = {
            s: {b.timestamp.date().isoformat(): b for b in bars}
            for s, bars in bars_by_sym.items()
        }
        self.px_idx = {
            s: {b.timestamp.date().isoformat(): float(b.close) for b in bars}
            for s, bars in bars_by_sym.items()
        }
        self.pending = []
        self.order_map = {}
        self.skipped = []
        self.equity_curve = []
        self.trades = []
        self.signals = []
        self.per_rule = {}
        self.entry_day = {}
        self.peak = {}
        self.prev_close = {}
        self.fired_today = set()
        self.fired_day = ""
        if self.intraday_rules and not minutes_by_day:
            self.skipped.append({
                "why": "规则集含日内规则，但无分钟线数据，"
                       "日内规则全程未触发（先 minute pull）"})
        self.frequency = "1m" if minutes_by_day else "1d"
        self._intraday_days = set()
        self._minute_window = {}
        self._minute_last = {}
        self._intraday_fired = set()

        minute_override = None
        minute_day_pc = None
        if minutes_by_day:
            minute_override = {}
            for (sym, day), rows in minutes_by_day.items():
                if not rows:
                    continue
                obid = self._obid(str(sym))
                bucket = minute_override.setdefault(obid, [])
                for r in rows:
                    bucket.append({
                        "ts": str(r[0]), "open": float(r[1]),
                        "high": float(r[2]), "low": float(r[3]),
                        "close": float(r[4]), "volume": float(r[5] or 0),
                        "amount": float(r[6] or 0) if len(r) > 6 else 0.0,
                    })
            # 每日前收盘（band 用；回测 price_limit=False，不让框架再判一次）
            minute_day_pc = {}
            for sym, bars in bars_by_sym.items():
                closes = sorted((b.timestamp.date().isoformat(),
                                 float(b.close)) for b in bars)
                pcmap = {}
                for i in range(1, len(closes)):
                    pcmap[closes[i][0]] = (closes[i - 1][1], closes[i][1])
                minute_day_pc[self._obid(sym)] = pcmap

        _register_mod()
        tmp = Path(tempfile.mkdtemp(prefix="pt-rq-backtest-"))
        ev_path = str(tmp / "evidence.json")
        model, rate = self._slippage_config()
        cfg = build_config(
            today=self.days[-1], data_db=self.data_db, bundle=self.bundle,
            symbols=sorted(bars_by_sym), init_cash=initial_cash,
            state_dir="", evidence=ev_path,
            require_bands=False,
            require_today_reference=False, ledger=False,
            frequency=self.frequency,
            fee=self.fee_cfg, slippage=rate, slippage_model=model,
            bars_override=bars_by_sym,
            minute_bars_override=minute_override,
            minute_day_prev_close=minute_day_pc,
            require_minute_prev_close=False)
        cfg["base"]["start_date"] = self.days[0]
        cfg["base"]["end_date"] = self.days[-1]
        cfg["base"]["run_type"] = "p"
        cfg["base"]["persist"] = False
        cfg["mod"]["ptpaper"]["today"] = self.days[-1]
        cfg["mod"]["ptpaper"]["state_dir"] = ""
        cfg["mod"]["ptpaper"]["ledger"] = False
        cfg["mod"]["ptpaper"]["evidence"] = ev_path
        cfg["mod"]["sys_analyser"]["enabled"] = False
        # 显式限价/涨跌停检查在策略层做；框架侧关掉 volume/price limit 以免双重口径
        cfg["mod"]["sys_simulation"]["price_limit"] = False
        cfg["mod"]["sys_simulation"]["volume_limit"] = False
        # 数据源的 volume 可能为 0（母库 kline 尾部/停牌），legacy 不看 volume；
        # 回测若保留 inactive_limit，会在“无成交量”日静默撤单，造成假 parity 差异。
        cfg["mod"]["sys_simulation"]["inactive_limit"] = False
        cfg["mod"]["sys_simulation"]["matching_type"] = "current_bar"

        def init(context):
            return None

        def handle_bar(context, bar_dict):
            if self.frequency == "1m":
                self._on_minute_bar(context, bar_dict)
            else:
                self._on_bar(context, bar_dict)

        def open_auction(context, bar_dict):
            self._on_open_auction(context, bar_dict)

        def after_trading(context):
            if self.frequency == "1m":
                # 日内模式没有 15:00 的日线 BAR 事件：收盘后统一做日线判定，
                # 次日 OPEN_AUCTION 执行（与 legacy 的 T 收盘→T+1 开盘同口径）。
                self._on_bar(context, None)
            self._on_after_trading(context)

        # rqalpha 默认在集合竞价**不叠加滑点**（base.py:_get_execution_price
        # `if open_auction: return deal_price`）；自研 Backtester 在 T+1 开盘
        # 上 ±固定滑点。回测要同口径，只在本适配器内给 open_auction 补滑点；
        # 生产 rq tick 不走这里。
        from rqalpha.mod.rqalpha_mod_sys_simulation.matcher.bar_matcher import (
            DefaultBarMatcher,
        )

        _orig_exec_price = DefaultBarMatcher._get_execution_price

        def _exec_price_with_auction_slippage(matcher, order, deal_price,
                                              open_auction):
            px = _orig_exec_price(matcher, order, deal_price, open_auction)
            if open_auction:
                return matcher._slippage_decider.get_trade_price(order, px)
            return px

        DefaultBarMatcher._get_execution_price = (
            _exec_price_with_auction_slippage)

        # 复权 bars 已含分红/拆股：关掉框架的公司行为派发，避免双重计算。
        # 原始 bars（adjust=raw）保留派发，与真实持仓口径一致。
        apply_corp = (self.corp_actions
                      if self.corp_actions is not None
                      else not bars_are_adjusted(bars_by_sym))
        _restore_corp = []
        if not apply_corp:
            from rqalpha.data.data_proxy import DataProxy

            for name in ("get_dividend", "get_split"):
                _restore_corp.append((DataProxy, name,
                                      getattr(DataProxy, name)))
            DataProxy.get_dividend = lambda self, order_book_id: None
            DataProxy.get_split = lambda self, order_book_id: None
        try:
            run_func(config=cfg, init=init, handle_bar=handle_bar,
                     open_auction=open_auction,
                     after_trading=after_trading)
        except BaseException as exc:                 # noqa: BLE001
            raise RuntimeError(f"rqalpha 回测失败：{type(exc).__name__}: {exc}") from exc
        finally:
            DefaultBarMatcher._get_execution_price = _orig_exec_price
            for cls, name, fn in _restore_corp:
                setattr(cls, name, fn)

        self._load_evidence(ev_path)
        res = BacktestResult(
            start=self.days[0], end=self.days[-1],
            initial_cash=float(initial_cash),
            final_equity=(self.equity_curve[-1]["equity"]
                          if self.equity_curve else float(initial_cash)),
            equity_curve=self.equity_curve,
            trades=self.trades,
            total_fees=round(sum(
                float(t.get("commission") or 0)
                + float(t.get("stamp_duty") or 0)
                + float(t.get("transfer_fee") or 0)
                for t in self.trades), 2),
            skipped=self.skipped,
            per_rule=self.per_rule,
            signals=self.signals,
            intraday_days=len(self._intraday_days),
        )
        try:
            from paper_trading.engine.provenance import backtest_fingerprint

            res.fingerprint = backtest_fingerprint(
                bars_by_sym=bars_by_sym, days=days, cfg=self.cfg,
                fee=self.fee, slippage_pct=self.slippage_pct,
                slippage_fixed=self.slippage_fixed,
                risk_cfg=self._risk_cfg, initial_cash=initial_cash,
                minutes_by_day=minutes_by_day)
            res.fingerprint["engine"] = "rqalpha"
            res.fingerprint["matching"] = (
                "open_auction+minute" if minutes_by_day else "open_auction")
        except Exception:                           # noqa: BLE001
            res.fingerprint = {"engine": "rqalpha"}
        return res

    def _load_evidence(self, path: str) -> None:
        p = Path(path)
        if not p.exists():
            return
        try:
            ev = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        shadow: dict[str, dict] = {}
        for t in ev.get("trades") or []:
            sym = self._sym(t.get("symbol") or "")
            side = str(t.get("side") or "").lower()
            vol = int(t.get("volume") or 0)
            px = float(t.get("price") or 0.0)
            comm = float(t.get("commission") or 0.0)
            stamp = float(t.get("tax") or 0.0)
            transfer = float(t.get("other_fees") or 0.0)
            fees = comm + stamp + transfer
            p = shadow.setdefault(sym, {"vol": 0, "avg": 0.0})
            pnl = None
            if side == "buy":
                newvol = p["vol"] + vol
                p["avg"] = ((p["avg"] * p["vol"] + px * vol + fees) / newvol
                            if newvol else 0.0)
                p["vol"] = newvol
            else:
                pnl = round((px * vol - fees) - p["avg"] * vol, 2)
                p["vol"] = max(0, p["vol"] - vol)
            oid = str(t.get("order_id") or "")
            rid = (self.order_map.get(oid) or ("", None))[0]
            rec = {
                "day": str(t.get("datetime") or "")[:10],
                "symbol": sym, "side": side, "volume": vol, "price": px,
                "amount": round(px * vol, 2),
                "commission": round(comm, 4),
                "stamp_duty": round(stamp, 4),
                "transfer_fee": round(transfer, 4),
                "rule": rid,
            }
            if pnl is not None:
                rec["pnl"] = pnl
            self.trades.append(rec)
            if rid:
                st = self.per_rule.setdefault(
                    rid, {"trades": 0, "pnl": 0.0, "fees": 0.0})
                st["trades"] += 1
                st["fees"] = round(st["fees"] + fees, 4)
                if pnl is not None:
                    st["pnl"] = round(st["pnl"] + pnl, 2)
        for r in ev.get("rejects") or []:
            self.skipped.append({
                "day": str(r.get("datetime") or "")[:10],
                "symbol": self._sym(r.get("symbol") or ""),
                "why": "框架拒绝：" + str(r.get("reason") or "")[:80],
            })
