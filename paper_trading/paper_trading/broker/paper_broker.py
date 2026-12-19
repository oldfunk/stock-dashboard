"""本地模拟撮合引擎。"""
from __future__ import annotations

import math
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Iterator, Optional

from paper_trading.models import (
    AccountSnapshot,
    Fill,
    Order,
    OrderStatus,
    OrderType,
    Position,
    TradingConfig,
)
from paper_trading.utils import fees
from paper_trading.utils import get_logger
from paper_trading.utils.trading_calendar import as_date, is_trading_day, load_holidays, next_trading_day

logger = get_logger(__name__)


class LedgerConsistencyError(RuntimeError):
    """外部引擎的成交与账本对不上（T47-G1）。

    这是钱类 fail-loud：宁可抛错停笔，也**不**把一笔"账本付不起/卖不出"的成交
    写进库——写坏的账本比少下一单严重得多，而且会污染后面所有 NAV 与门禁判定。
    """


class PaperBroker:
    """
    本地模拟撮合器。

    职责：
    - 管理账户资金与持仓
    - 撮合订单（支持滑点）
    - 计算交易成本（佣金/印花税/过户费）
    - T+1 持仓冻结
    - 持久化到 paper_account.db
    """

    def __init__(
        self,
        db_path: str | Path = "paper_account.db",
        config: Optional[TradingConfig] = None,
    ) -> None:
        self.db_path = Path(db_path)
        self.config = config or TradingConfig()
        from paper_trading.engine import matching
        self.max_volume_participation = matching.validate_rate(
            getattr(self.config, "max_volume_participation", 0.0))
        self.max_volume_participation_shadow = matching.validate_rate(
            getattr(self.config, "max_volume_participation_shadow", 0.0),
            name="max_volume_participation_shadow")
        self._init_schema()
        self._ensure_account()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS account (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    cash REAL NOT NULL,
                    initial_cash REAL NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS positions (
                    symbol TEXT PRIMARY KEY,
                    total_volume INTEGER NOT NULL,
                    available_volume INTEGER NOT NULL,
                    avg_cost REAL NOT NULL,
                    last_update TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS orders (
                    order_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    direction INTEGER NOT NULL,
                    volume INTEGER NOT NULL,
                    order_type TEXT NOT NULL,
                    limit_price REAL,
                    status TEXT NOT NULL,
                    filled_volume INTEGER DEFAULT 0,
                    filled_price REAL DEFAULT 0.0,
                    commission REAL DEFAULT 0.0,
                    stamp_duty REAL DEFAULT 0.0,
                    transfer_fee REAL DEFAULT 0.0,
                    created_at TEXT NOT NULL,
                    filled_at TEXT,
                    strategy TEXT
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS fills (
                    fill_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    order_id INTEGER NOT NULL,
                    symbol TEXT NOT NULL,
                    direction INTEGER NOT NULL,
                    volume INTEGER NOT NULL,
                    price REAL NOT NULL,
                    commission REAL NOT NULL,
                    stamp_duty REAL NOT NULL,
                    transfer_fee REAL NOT NULL,
                    timestamp TEXT NOT NULL,
                    strategy TEXT
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS nav_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    cash REAL NOT NULL,
                    market_value REAL NOT NULL,
                    total_value REAL NOT NULL,
                    available_cash REAL NOT NULL,
                    pnl REAL NOT NULL,
                    pnl_pct REAL NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS t1_freeze (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    volume INTEGER NOT NULL,
                    freeze_date TEXT NOT NULL,
                    unfreeze_date TEXT NOT NULL,
                    is_unfrozen INTEGER DEFAULT 0
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS op_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    action TEXT NOT NULL,
                    params TEXT,
                    ok INTEGER NOT NULL,
                    result TEXT,
                    cash_after REAL,
                    total_value_after REAL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS agent_plans (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    plan_date TEXT NOT NULL,
                    symbols TEXT NOT NULL,
                    plan_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at TEXT NOT NULL,
                    executed_at TEXT
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS agent_decisions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    decision_date TEXT NOT NULL,
                    plan_id INTEGER,
                    mode TEXT NOT NULL DEFAULT 'live',
                    from_plan INTEGER NOT NULL DEFAULT 0,
                    pool_source TEXT NOT NULL DEFAULT 'config',
                    summary TEXT NOT NULL DEFAULT '',
                    actions_json TEXT NOT NULL DEFAULT '[]',
                    conditions_json TEXT NOT NULL DEFAULT '[]',
                    result_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                )
            """)
            self._migrate_positions(conn)
            self._migrate_strategy_columns(conn)

    def _migrate_strategy_columns(self, conn) -> None:
        """G3-1b：旧库给 orders/fills 补 strategy 列（幂等，不重建表）。"""
        for table in ("orders", "fills"):
            cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
            if "strategy" not in cols:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN strategy TEXT")

    def _migrate_positions(self, conn) -> None:
        """旧库加列 + 回填持仓元数据（M1-A：time_stop/trailing_stop 可信）。

        - entry_day：取该标的最早买入成交日；查不到成交就按今天（保守：宁可晚报
          时间止损，不可凭空早卖）。
        - peak_price：至少不低于成本价；建仓以来真实高点由引擎盘中用日线补齐。
        迁移幂等，可重复执行。
        """
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(positions)")}
        if "entry_day" not in cols:
            conn.execute("ALTER TABLE positions ADD COLUMN entry_day TEXT")
        if "peak_price" not in cols:
            conn.execute("ALTER TABLE positions ADD COLUMN peak_price REAL DEFAULT 0")
        rows = conn.execute(
            "SELECT symbol FROM positions WHERE entry_day IS NULL OR entry_day = ''"
        ).fetchall()
        today = datetime.now().date().isoformat()
        for r in rows:
            row = conn.execute(
                "SELECT MIN(substr(timestamp, 1, 10)) AS d FROM fills"
                " WHERE symbol = ? AND direction = 1", (r["symbol"],),
            ).fetchone()
            conn.execute("UPDATE positions SET entry_day = ? WHERE symbol = ?",
                         ((row["d"] if row and row["d"] else today), r["symbol"]))
        conn.execute(
            "UPDATE positions SET peak_price = MAX(COALESCE(peak_price, 0), avg_cost)"
            " WHERE peak_price IS NULL OR peak_price < avg_cost"
        )

    def _ensure_account(self) -> None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM account WHERE id = 1").fetchone()
            if not row:
                conn.execute(
                    "INSERT INTO account (id, cash, initial_cash, created_at) VALUES (1, ?, ?, ?)",
                    (self.config.initial_cash, self.config.initial_cash,
                     datetime.now().isoformat()),
                )
                logger.info(f"Account initialized with cash={self.config.initial_cash}")

    def get_cash(self) -> float:
        with self._connect() as conn:
            row = conn.execute("SELECT cash FROM account WHERE id = 1").fetchone()
        return float(row["cash"])

    def get_position(self, symbol: str) -> Optional[Position]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM positions WHERE symbol = ?", (symbol,)
            ).fetchone()
        if not row:
            return None
        return self._row_to_position(row)

    @staticmethod
    def _row_to_position(row) -> Position:
        return Position(
            symbol=row["symbol"],
            total_volume=row["total_volume"],
            available_volume=row["available_volume"],
            avg_cost=row["avg_cost"],
            last_update=datetime.fromisoformat(row["last_update"]),
            entry_day=str(row["entry_day"] or ""),
            peak_price=float(row["peak_price"] or 0.0),
        )

    def get_all_positions(self) -> list[Position]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM positions").fetchall()
        return [self._row_to_position(r) for r in rows]

    def update_peak_price(self, symbol: str, price: float) -> None:
        """更新持仓期最高价（trailing_stop 用；落库，重启不丢）。"""
        if price <= 0:
            return
        with self._connect() as conn:
            conn.execute(
                "UPDATE positions SET peak_price = MAX(COALESCE(peak_price, 0), ?),"
                " last_update = ? WHERE symbol = ?",
                (float(price), datetime.now().isoformat(), symbol),
            )

    def _calc_buy_cost(self, amount: float) -> tuple[float, float]:
        """计算买入成本: (佣金, 过户费)。

        公式在 `utils/fees.py`（T51 口径唯一）：回测 FeeModel 与 `m3 verify`
        的重算走的是同一个函数，所以"账本记的费用"与"检查说应该记的费用"
        不可能各自漂移成两把尺子。
        """
        return fees.buy_cost(self.config, amount)

    def _calc_sell_cost(self, amount: float) -> tuple[float, float, float]:
        """计算卖出成本: (佣金, 印花税, 过户费)。公式同样在 `utils/fees.py`。"""
        return fees.sell_cost(self.config, amount)

    def _apply_slippage(self, price: float, direction: int) -> float:
        """应用滑点并按最小变动价位(0.01元)取整。direction=1买入(加价), direction=-1卖出(减价)。"""
        if self.config.use_slippage_pct:
            slippage = price * self.config.slippage_pct
        else:
            slippage = self.config.slippage_fixed
        return round(price + direction * slippage + 1e-9, 2)

    def _fill_price(self, order: Order) -> float:
        """限价单成交价**不得越过限价**。

        旧实现直接 `limit ± slippage`，导致买单成交高于限价、卖单低于限价
        （:8081 实测 6.68→6.69、22.90→22.89、49.30→49.29）。限价单的语义是
        “不差于限价”，滑点只能落在限价内：买 `min(..., limit)`、
        卖 `max(..., limit)`。市价/无 limit 的路径保持原样。
        """
        px = self._apply_slippage(order.limit_price or 0.0, order.direction)
        if order.limit_price:
            px = (min(px, order.limit_price) if order.direction == 1
                  else max(px, order.limit_price))
        return round(px, 2)

    def _holidays(self) -> set[str]:
        try:
            return load_holidays(getattr(self.config, "holidays", ()))
        except Exception:
            return set()

    @staticmethod
    def limit_pct_for(symbol: str) -> float:
        """涨跌停幅度：科创688/创业300为20%，北交所8/4开头为30%，其余10%（含ST简化为10%）。"""
        from paper_trading.engine.matching import limit_pct_for as _lp
        return _lp(symbol)

    def _reject(self, order: Order, reason: str) -> Order:
        order.status = OrderStatus.REJECTED
        order.reason = reason
        logger.warning(f"Order rejected: {reason}")
        self._persist_order(order)
        return order

    def _log_shadow(self, *, symbol: str, volume: int, rec: dict,
                    source: str = "broker", direction: int = 1) -> None:
        """G2-3 影子统计：只落 `matching:shadow` 流水，不改变订单结果。

        写流水失败必须吞掉：影子是诊断信息，不能让它把真实成交搞挂。
        """
        try:
            self.log_operation(
                "matching:shadow",
                params={"symbol": symbol,
                        "direction": int(direction),
                        "volume": int(volume),
                        "ref_volume": rec.get("ref_volume"),
                        "rate": rec.get("rate"),
                        "allowed": rec.get("allowed"),
                        "source": source},
                ok=True,
                result={"would_reject": True,
                        "reason": rec.get("reason")},
            )
        except Exception:                  # noqa: BLE001 - 诊断失败不阻断成交
            logger.warning("matching shadow 记录失败（忽略）", exc_info=True)

    def log_matching_shadow(self, *, symbol: str, volume: int,
                            ref_volume: Optional[int],
                            source: str = "broker",
                            rate: Optional[float] = None) -> Optional[dict]:
        """对任意买入意图做影子判定并留痕（rqalpha 路径也走这里）。

        返回影子记录（本应拒）或 None（通过/未启用）。**不改订单、不拒单**。
        """
        try:
            use_rate = (self.max_volume_participation_shadow
                        if rate is None else float(rate))
        except (TypeError, ValueError):
            return None
        if use_rate <= 0:
            return None
        from paper_trading.engine import matching

        rec = matching.shadow_buy_volume(int(volume), ref_volume, use_rate)
        if rec:
            self._log_shadow(symbol=symbol, volume=int(volume), rec=rec,
                             source=source)
        return rec

    def submit_order(self, order: Order) -> Order:
        """
        提交订单并撮合。

        Returns:
            更新后的 Order 对象（拒绝单也会落库，status=REJECTED）
        """
        # A股基础校验：100股整数倍
        if order.volume <= 0 or order.volume % 100 != 0:
            return self._reject(order, f"volume must be positive multiple of 100, got {order.volume}")
        # 科创板（688）买入最低 200 股（简化：按 100 股整数倍且 ≥200，与真实"200 股起、1 股递增"有差异，文档标注）
        if order.direction == 1 and order.symbol.startswith("688") and order.volume < 200:
            return self._reject(order, f"科创板买入最低 200 股，got {order.volume}")
        # 涨跌停检查（有 prev_close 才做）
        if order.prev_close and order.limit_price:
            pct = self.limit_pct_for(order.symbol)
            up = order.prev_close * (1 + pct)
            dn = order.prev_close * (1 - pct)
            if order.direction == 1 and order.limit_price > up + 1e-9:
                return self._reject(order, f"buy price {order.limit_price:.2f} over limit-up {up:.2f}")
            if order.direction == -1 and order.limit_price < dn - 1e-9:
                return self._reject(order, f"sell price {order.limit_price:.2f} below limit-down {dn:.2f}")
        # high/low 穿价检查（有参考bar才做，避免盘外幻影成交）
        if order.limit_price and order.ref_high and order.ref_low:
            if order.direction == 1 and order.limit_price < order.ref_low - 1e-9:
                return self._reject(order, f"buy limit {order.limit_price:.2f} below bar low {order.ref_low:.2f}")
            if order.direction == -1 and order.limit_price > order.ref_high + 1e-9:
                return self._reject(order, f"sell limit {order.limit_price:.2f} above bar high {order.ref_high:.2f}")
        # 撮合细化 v1：一字板/涨跌停排队近似（默认 rate=0 不影响旧行为）
        from paper_trading.engine import matching
        lock = matching.locked_limit_reason(
            order.direction, order.limit_price, order.ref_close,
            order.prev_close, order.symbol)
        if lock:
            return self._reject(order, lock)
        # 撮合细化 v1：买入成交量参与率；卖出豁免
        if order.direction == 1:
            vol_why = matching.check_buy_volume(
                order.volume, order.ref_volume, self.max_volume_participation)
            if vol_why:
                return self._reject(order, vol_why)
            # G2-3 影子统计：只记录“按影子率本应拒”，不实际拒。
            self.log_matching_shadow(symbol=order.symbol,
                                     volume=order.volume,
                                     ref_volume=order.ref_volume,
                                     source="broker")
        # 买入: 检查资金
        if order.direction == 1:
            est_price = order.limit_price or 0.0
            if est_price <= 0:
                order.status = OrderStatus.REJECTED
                logger.warning(f"Order rejected: no limit price for market buy {order.symbol}")
                self._persist_order(order)
                return order
            exec_price = self._fill_price(order)
            amount = exec_price * order.volume
            commission, transfer_fee = self._calc_buy_cost(amount)
            total_cost = amount + commission + transfer_fee
            if total_cost > self.get_cash():
                order.status = OrderStatus.REJECTED
                logger.warning(
                    f"Order rejected: insufficient cash. Need {total_cost:.2f}, have {self.get_cash():.2f}"
                )
                self._persist_order(order)
                return order

        # 卖出: 检查可用持仓
        if order.direction == -1:
            pos = self.get_position(order.symbol)
            if not pos or pos.available_volume < order.volume:
                order.status = OrderStatus.REJECTED
                logger.warning(
                    f"Order rejected: insufficient available volume for {order.symbol}. "
                    f"Need {order.volume}, have {pos.available_volume if pos else 0}"
                )
                self._persist_order(order)
                return order

        # 撮合
        exec_price = self._fill_price(order)
        amount = exec_price * order.volume

        if order.direction == 1:
            commission, transfer_fee = self._calc_buy_cost(amount)
            stamp_duty = 0.0
            total_cost = amount + commission + transfer_fee
            self._execute_buy(order, exec_price, amount, commission, transfer_fee)
        else:
            commission, stamp_duty, transfer_fee = self._calc_sell_cost(amount)
            net_proceeds = amount - commission - stamp_duty - transfer_fee
            self._execute_sell(order, exec_price, amount, commission, stamp_duty, transfer_fee)

        order.status = OrderStatus.FILLED
        order.filled_volume = order.volume
        order.filled_price = exec_price
        order.commission = commission
        order.stamp_duty = stamp_duty
        order.transfer_fee = transfer_fee
        order.filled_at = datetime.now()

        self._persist_order(order)
        self._persist_fill(order)
        logger.info(
            f"Order filled: {'BUY' if order.direction == 1 else 'SELL'} "
            f"{order.volume} {order.symbol} @ {exec_price:.3f}"
        )
        return order

    def apply_external_fill(self, *, symbol: str, direction: int, volume: int,
                            price: float, commission: float = 0.0,
                            stamp_duty: float = 0.0, transfer_fee: float = 0.0,
                            filled_at: Optional[datetime] = None,
                            order_type: Optional[OrderType] = None,
                            strategy: str = ""):
        """把**外部引擎已经成交**的结果落进账本（T47-G1，rqalpha 是撮合真相源）。

        与 `submit_order` 的区别就是这条路径存在的全部理由：
        **不重判价格、不加滑点、不重算费用、不重做涨跌停/资金校验的"决定"**——
        那些判定已经在框架里做完了（L1 数值红线：影响成交价/持仓/盈亏的数值
        必须来自框架返回值）。这里只做两件事：
        1. **一致性守卫**：钱不够/仓不够直接抛 `LedgerConsistencyError`。
           引擎算出的结果与账本对不上时，写坏账本比不下单严重得多 ⇒ fail-loud；
        2. 复用既有的落账原语（`_execute_buy/_execute_sell/_persist_order/_persist_fill`），
           所以 avg_cost 含费、T+1 冻结、`t1_freeze` 解冻日、peak_price 等口径
           与旧线**一字不差**——两条线共用一份账本算法，不另写一套。
        """
        sym = str(symbol).strip().zfill(6)
        vol = int(volume)
        px = float(price)
        if vol <= 0 or px <= 0:
            raise LedgerConsistencyError(
                f"外部成交非法：{sym} direction={direction} volume={vol} price={px}")
        if int(direction) not in (1, -1):
            raise LedgerConsistencyError(f"外部成交方向必须是 1/-1，收到 {direction!r}")
        amount = px * vol
        commission = float(commission or 0.0)
        stamp_duty = float(stamp_duty or 0.0)
        transfer_fee = float(transfer_fee or 0.0)

        order = Order(symbol=sym, direction=int(direction), volume=vol,
                      order_type=order_type or OrderType.LIMIT, limit_price=px,
                      strategy=str(strategy or ""))
        if int(direction) == 1:
            need = amount + commission + transfer_fee
            have = self.get_cash()
            if need > have + 1e-6:
                raise LedgerConsistencyError(
                    f"引擎要买 {sym} {vol} 股花 {need:.2f}，账本只有 {have:.2f}"
                    f"——两本账已分叉，先归因再写库")
            self._execute_buy(order, px, amount, commission, transfer_fee)
        else:
            pos = self.get_position(sym)
            avail = int(pos.available_volume) if pos else 0
            if avail < vol:
                raise LedgerConsistencyError(
                    f"引擎要卖 {sym} {vol} 股，账本可卖只有 {avail}"
                    f"——两本账已分叉，先归因再写库")
            self._execute_sell(order, px, amount, commission, stamp_duty, transfer_fee)

        order.status = OrderStatus.FILLED
        order.filled_volume = vol
        order.filled_price = px
        order.commission = commission
        order.stamp_duty = stamp_duty
        order.transfer_fee = transfer_fee
        order.filled_at = filled_at or datetime.now()
        self._persist_order(order)
        self._persist_fill(order)
        logger.info("外部成交落账: %s %s %s @ %.4f 费 %.4f",
                    "BUY" if order.direction == 1 else "SELL", vol, sym, px,
                    commission + stamp_duty + transfer_fee)
        return order

    @staticmethod
    def _normalize_rqalpha_snapshot(snapshot: dict, today: Optional[str] = None
                                    ) -> tuple[float, dict[str, dict], str]:
        """校验并归一 rqalpha 账户快照 -> `(cash, {sym6: info}, today_iso)`。"""
        if not isinstance(snapshot, dict):
            raise LedgerConsistencyError("rqalpha 快照非法：不是 JSON object")
        if snapshot.get("error"):
            raise LedgerConsistencyError(
                f"rqalpha 账户快照采集失败：{snapshot.get('error')}")
        if "cash" not in snapshot or "positions" not in snapshot:
            raise LedgerConsistencyError("rqalpha 快照缺少 cash/positions")
        try:
            cash = float(snapshot.get("cash"))
        except (TypeError, ValueError) as exc:
            raise LedgerConsistencyError(f"rqalpha 快照 cash 非法：{snapshot.get('cash')!r}") from exc
        if not math.isfinite(cash):
            raise LedgerConsistencyError("rqalpha 快照 cash 非有限数")
        raw_pos = snapshot.get("positions")
        if not isinstance(raw_pos, dict):
            raise LedgerConsistencyError("rqalpha 快照 positions 不是对象")
        norm: dict[str, dict] = {}
        for ob, info in raw_pos.items():
            if not isinstance(info, dict):
                raise LedgerConsistencyError(f"rqalpha 快照持仓 {ob!r} 非法")
            code = str(ob).split(".")[0].strip().zfill(6)
            if not code.isdigit() or len(code) != 6:
                raise LedgerConsistencyError(f"rqalpha 快照持仓代码非法：{ob!r}")
            try:
                qty = int(info.get("quantity") or 0)
                if "closable" in info:
                    closable = int(info.get("closable") or 0)
                else:
                    closable = qty - int(info.get("non_closable") or 0)
                avg_price = float(info.get("avg_price") or 0.0)
                last_price = float(info.get("last_price") or 0.0)
            except (TypeError, ValueError) as exc:
                raise LedgerConsistencyError(
                    f"rqalpha 快照持仓 {code} 字段非法：{info!r}") from exc
            if qty < 0 or closable < 0 or closable > qty:
                raise LedgerConsistencyError(
                    f"rqalpha 快照持仓 {code} 数量非法：quantity={qty} closable={closable}")
            if not (math.isfinite(avg_price) and math.isfinite(last_price)):
                raise LedgerConsistencyError(f"rqalpha 快照持仓 {code} 价格非有限数")
            if qty == 0:
                continue
            if code in norm:
                raise LedgerConsistencyError(f"rqalpha 快照重复持仓代码：{code}")
            norm[code] = {
                "quantity": qty, "closable": closable,
                "avg_price": avg_price, "last_price": last_price,
            }
        today_iso = str(today or datetime.now().date().isoformat())[:10]
        return cash, norm, today_iso

    def validate_rqalpha_snapshot(self, snapshot: dict, *,
                                  today: Optional[str] = None) -> bool:
        """只做结构与数值校验（不写库）；供 post_session 在写入前 fail-closed。"""
        self._normalize_rqalpha_snapshot(snapshot, today)
        return True

    def apply_rqalpha_snapshot(self, snapshot: dict, *,
                               today: Optional[str] = None) -> dict:
        """把 rqalpha 会话结算后的账户快照写成账本权威投影（Phase L2）。

        现金、持仓数量、T+1 可卖量以框架快照为唯一来源（不再自研公式重算）；
        `avg_cost`（含费成本）/`entry_day`/`peak_price` 仍由成交审计维护为成本
        元数据（rqalpha `init_positions` 不带历史成本）；未解冻 `t1_freeze` 按
        `quantity - closable` 重建并保留已有待解冻日期（只在框架已可卖时解冻）。
        """
        cash, norm, today_iso = self._normalize_rqalpha_snapshot(snapshot, today)
        now_iso = datetime.now().isoformat()
        with self._connect() as conn:
            existing_rows = conn.execute(
                "SELECT symbol, total_volume, available_volume, avg_cost,"
                " entry_day, peak_price FROM positions").fetchall()
            existing = {str(r["symbol"]): dict(r) for r in existing_rows}
            pending_rows = conn.execute(
                "SELECT id, symbol, volume, freeze_date, unfreeze_date"
                " FROM t1_freeze WHERE is_unfrozen = 0 ORDER BY id").fetchall()
            pending_by_sym: dict[str, list[dict]] = {}
            for r in pending_rows:
                pending_by_sym.setdefault(str(r["symbol"]), []).append(dict(r))

            cur = conn.execute("UPDATE account SET cash = ? WHERE id = 1", (cash,))
            if cur.rowcount == 0:
                raise LedgerConsistencyError("账本 account 行不存在，无法写入快照")

            keep: list[str] = []
            for sym, info in norm.items():
                qty = int(info["quantity"])
                closable = int(info["closable"])
                ex = existing.get(sym)
                if ex:
                    avg_cost = float(ex.get("avg_cost") or 0.0)
                    entry_day = str(ex.get("entry_day") or today_iso)
                    peak = float(ex.get("peak_price") or 0.0)
                else:
                    avg_cost = (info["avg_price"] or info["last_price"] or 0.0)
                    entry_day = today_iso
                    peak = max(avg_cost, info["last_price"] or 0.0)
                if peak <= 0:
                    peak = max(avg_cost, info["last_price"] or 0.0)
                conn.execute(
                    """INSERT INTO positions
                       (symbol, total_volume, available_volume, avg_cost,
                        last_update, entry_day, peak_price)
                       VALUES (?,?,?,?,?,?,?)
                       ON CONFLICT(symbol) DO UPDATE SET
                         total_volume=excluded.total_volume,
                         available_volume=excluded.available_volume,
                         avg_cost=excluded.avg_cost,
                         last_update=excluded.last_update,
                         entry_day=excluded.entry_day,
                         peak_price=excluded.peak_price""",
                    (sym, qty, closable, avg_cost, now_iso, entry_day, peak))
                keep.append(sym)
            if keep:
                marks = ",".join("?" for _ in keep)
                conn.execute(f"DELETE FROM positions WHERE symbol NOT IN ({marks})", keep)
            else:
                conn.execute("DELETE FROM positions")

            all_syms = sorted(set(pending_by_sym) | set(norm))
            next_unfreeze = next_trading_day(
                date.fromisoformat(today_iso), self._holidays(), steps=1).isoformat()
            for sym in all_syms:
                info = norm.get(sym)
                qty = int(info["quantity"]) if info else 0
                closable = int(info["closable"]) if info else 0
                frozen = max(0, qty - closable)
                rows = pending_by_sym.get(sym) or []
                if frozen <= 0:
                    conn.execute(
                        "UPDATE t1_freeze SET is_unfrozen = 1"
                        " WHERE symbol = ? AND is_unfrozen = 0", (sym,))
                    continue
                future_dates = [str(r["unfreeze_date"]) for r in rows
                                if str(r.get("unfreeze_date") or "") > today_iso]
                unfreeze = min(future_dates) if future_dates else next_unfreeze
                conn.execute(
                    "DELETE FROM t1_freeze WHERE symbol = ? AND is_unfrozen = 0",
                    (sym,))
                conn.execute(
                    """INSERT INTO t1_freeze
                       (symbol, volume, freeze_date, unfreeze_date, is_unfrozen)
                       VALUES (?,?,?,?,0)""",
                    (sym, frozen, today_iso, unfreeze))
        frozen_out = {s: int(info["quantity"]) - int(info["closable"])
                      for s, info in norm.items()
                      if int(info["quantity"]) > int(info["closable"])}
        return {"ok": True, "today": today_iso, "cash": cash,
                "positions": len(norm), "frozen": frozen_out}

    def _execute_buy(
        self, order: Order, price: float, amount: float,
        commission: float, transfer_fee: float,
    ) -> None:
        """执行买入：扣资金、加持仓、冻结T+1。"""
        total_cost = amount + commission + transfer_fee
        with self._connect() as conn:
            conn.execute(
                "UPDATE account SET cash = cash - ? WHERE id = 1",
                (total_cost,),
            )
            # 更新持仓（avg_cost 含买入费用，与券商交割单口径一致）
            pos = self.get_position(order.symbol)
            full_cost = amount + commission + transfer_fee
            today = datetime.now().date().isoformat()
            if pos:
                new_total = pos.total_volume + order.volume
                new_avg = (pos.avg_cost * pos.total_volume + full_cost) / new_total
                conn.execute(
                    """UPDATE positions SET total_volume=?, available_volume=?,
                       avg_cost=?, last_update=?,
                       entry_day=COALESCE(NULLIF(entry_day, ''), ?),
                       peak_price=MAX(COALESCE(peak_price, 0), ?)
                       WHERE symbol=?""",
                    (new_total, pos.available_volume, new_avg,
                     datetime.now().isoformat(), today, price, order.symbol),
                )
            else:
                conn.execute(
                    """INSERT INTO positions (symbol, total_volume, available_volume,
                       avg_cost, last_update, entry_day, peak_price)
                       VALUES (?, ?, 0, ?, ?, ?, ?)""",
                    (order.symbol, order.volume, full_cost / order.volume,
                     datetime.now().isoformat(), today, price),
                )
            # T+1 冻结：解冻日为下一交易日（跳周末/节假日）
            today = datetime.now().date()
            unfreeze = next_trading_day(today, self._holidays(), steps=1)
            conn.execute(
                """INSERT INTO t1_freeze (symbol, volume, freeze_date, unfreeze_date, is_unfrozen)
                   VALUES (?, ?, ?, ?, 0)""",
                (order.symbol, order.volume, today.isoformat(), unfreeze.isoformat()),
            )

    def _execute_sell(
        self, order: Order, price: float, amount: float,
        commission: float, stamp_duty: float, transfer_fee: float,
    ) -> None:
        """执行卖出：加资金、减持仓。"""
        net_proceeds = amount - commission - stamp_duty - transfer_fee
        with self._connect() as conn:
            conn.execute(
                "UPDATE account SET cash = cash + ? WHERE id = 1",
                (net_proceeds,),
            )
            pos = self.get_position(order.symbol)
            if pos:
                new_total = pos.total_volume - order.volume
                new_available = pos.available_volume - order.volume
                if new_total == 0:
                    conn.execute("DELETE FROM positions WHERE symbol = ?", (order.symbol,))
                else:
                    conn.execute(
                        """UPDATE positions SET total_volume=?, available_volume=?,
                           last_update=? WHERE symbol=?""",
                        (new_total, new_available, datetime.now().isoformat(), order.symbol),
                    )

    def _persist_order(self, order: Order) -> None:
        with self._connect() as conn:
            cur = conn.execute(
                """INSERT INTO orders (symbol, direction, volume, order_type, limit_price,
                   status, filled_volume, filled_price, commission, stamp_duty, transfer_fee,
                   created_at, filled_at, strategy)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (order.symbol, order.direction, order.volume,
                 order.order_type.value, order.limit_price, order.status.value,
                 order.filled_volume, order.filled_price, order.commission,
                 order.stamp_duty, order.transfer_fee,
                 order.created_at.isoformat(),
                 order.filled_at.isoformat() if order.filled_at else None,
                 str(order.strategy or "")),
            )
            order.order_id = cur.lastrowid

    def _persist_fill(self, order: Order) -> None:
        with self._connect() as conn:
            cur = conn.execute(
                """INSERT INTO fills (order_id, symbol, direction, volume, price,
                   commission, stamp_duty, transfer_fee, timestamp, strategy)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (order.order_id, order.symbol, order.direction, order.volume,
                 order.filled_price, order.commission, order.stamp_duty,
                 order.transfer_fee,
                 order.filled_at.isoformat() if order.filled_at else None,
                 str(order.strategy or "")),
            )

    def set_order_strategy(self, order_id: int, strategy: str) -> None:
        """G3-1b：rqalpha 成交落账后补策略归属（orders/fills 同步）。"""
        sid = str(strategy or "")
        if not sid:
            return
        with self._connect() as conn:
            conn.execute("UPDATE orders SET strategy=? WHERE order_id=?",
                         (sid, int(order_id)))
            conn.execute("UPDATE fills SET strategy=? WHERE order_id=?",
                         (sid, int(order_id)))

    def unfreeze_t1(self, date: Optional[datetime | date] | str = None) -> int:
        """
        解冻 T+1 持仓。将指定日期之前冻结的持仓标记为可用。

        Args:
            date: 结算日期，接受 datetime/date/ISO 字符串，缺省为今天。

        Returns:
            解冻的笔数
        """
        target_date = as_date(date or datetime.now()).isoformat()
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT * FROM t1_freeze WHERE unfreeze_date <= ? AND is_unfrozen = 0""",
                (target_date,),
            ).fetchall()
            count = 0
            for row in rows:
                conn.execute(
                    "UPDATE positions SET available_volume = available_volume + ? WHERE symbol = ?",
                    (row["volume"], row["symbol"]),
                )
                conn.execute(
                    "UPDATE t1_freeze SET is_unfrozen = 1 WHERE id = ?",
                    (row["id"],),
                )
                count += 1
            if count > 0:
                logger.info(f"Unfroze {count} T+1 positions for {target_date}")
            return count

    def apply_corporate_action(
        self,
        symbol: str,
        ex_date: str,
        cash_per_share: float = 0.0,
        share_ratio: float = 0.0,
    ) -> dict:
        """人工确认后的除权除息调整（M1 降级保护：不自动，必须有调用才动账）。

        口径（M1 简化，文档标注）：
        - 现金分红：税前金额入账（`cash += 总股数 × 每股红利`），分红税 M1.5 细化。
        - 送转股：`share_ratio` 为每股比例（10 送 3 → 0.3）；新增股数向下取整，
          只加到总股数、不加可用量（送股上市日晚于除权日，保守不可卖）。
        - 成本：总成本先扣现金分红，再摊到新股数；移动止盈峰值同步除权
          （`(peak - 每股红利) / (1 + 送转比例)`），避免除权日机械触发假止损。

        全程写 op_log，可审计。
        """
        cash_per_share = float(cash_per_share or 0.0)
        share_ratio = float(share_ratio or 0.0)
        if cash_per_share < 0 or share_ratio < 0 or share_ratio > 10:
            return {"ok": False, "why": "分红/送转参数越界"}
        pos = self.get_position(symbol)
        if not pos or pos.total_volume <= 0:
            return {"ok": False, "why": f"无 {symbol} 持仓，无需调整"}
        bonus = int(pos.total_volume * share_ratio)
        dividend = round(pos.total_volume * cash_per_share, 2)
        new_total = pos.total_volume + bonus
        adj = 1.0 + share_ratio
        old_basis = pos.avg_cost * pos.total_volume
        new_avg = (max(0.0, old_basis - dividend) / new_total) if new_total else 0.0
        new_peak = max(0.0, (max(pos.peak_price, pos.avg_cost) - cash_per_share) / adj)
        with self._connect() as conn:
            if dividend:
                conn.execute("UPDATE account SET cash = cash + ? WHERE id = 1",
                             (dividend,))
            conn.execute(
                "UPDATE positions SET total_volume=?, avg_cost=?, peak_price=?,"
                " last_update=? WHERE symbol=?",
                (new_total, round(new_avg, 6), round(new_peak, 4),
                 datetime.now().isoformat(), symbol),
            )
        summary = {"ok": True, "symbol": symbol, "ex_date": str(ex_date),
                   "cash_dividend": dividend, "bonus_shares": bonus,
                   "total_volume": new_total, "avg_cost": round(new_avg, 4),
                   "peak_price": round(new_peak, 4)}
        self.log_operation("corporate:apply",
                           {"symbol": symbol, "ex_date": str(ex_date),
                            "cash_per_share": cash_per_share,
                            "share_ratio": share_ratio},
                           True, summary)
        logger.info(f"Corporate action applied: {summary}")
        return summary

    def get_nav(self, current_prices: dict[str, float]) -> AccountSnapshot:
        """计算当前 NAV。"""
        cash = self.get_cash()
        positions = self.get_all_positions()
        market_value = sum(
            p.total_volume * current_prices.get(p.symbol, 0.0) for p in positions
        )
        total_value = cash + market_value
        with self._connect() as conn:
            row = conn.execute("SELECT initial_cash FROM account WHERE id = 1").fetchone()
        initial_cash = float(row["initial_cash"])
        pnl = total_value - initial_cash
        pnl_pct = pnl / initial_cash if initial_cash > 0 else 0.0
        return AccountSnapshot(
            timestamp=datetime.now(),
            cash=cash,
            market_value=market_value,
            total_value=total_value,
            available_cash=cash,
            pnl=pnl,
            pnl_pct=pnl_pct,
        )

    def record_nav(self, snapshot: AccountSnapshot) -> None:
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO nav_history (timestamp, cash, market_value, total_value,
                   available_cash, pnl, pnl_pct) VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (snapshot.timestamp.isoformat(), snapshot.cash, snapshot.market_value,
                 snapshot.total_value, snapshot.available_cash, snapshot.pnl, snapshot.pnl_pct),
            )

    def has_sell_fill_on(self, symbol: str, day: str) -> bool:
        """当日该标的是否已有卖出成交（条件单买入的「离场优先」闸）。"""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM fills WHERE symbol = ? AND direction = -1 "
                "AND substr(timestamp, 1, 10) = ? LIMIT 1",
                (symbol, day),
            ).fetchone()
        return bool(row)

    def has_nav_for_day(self, day: str) -> bool:
        """NAV 幂等的**统一判据**（Q7-D1，2026-11-12）：三条并查。

        1. `nav_history` 当天有行（**timestamp** 当天）——RunDaily 每日首笔
           直接写 nav_history 且不留 op_log，只靠这条看见它；
        2. `op_log` 的 `nav:close`（旧线，业务日补记在 result.date）；
        3. `op_log` 的 `rq-nav`（新线）。

        此前 rq 侧查三条、旧线只查第 2 条 ⇒ rq 先写后旧线看不见 ⇒ 同日两行。
        `ledger.record_close_nav` 与 `agent/loop._snapshot_close_nav` 共用本方法。
        """
        try:
            import sqlite3
            c = sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True)
            try:
                n = c.execute(
                    "SELECT COUNT(*) FROM nav_history WHERE timestamp LIKE ?",
                    (f"{day}%",)).fetchone()[0]
                if n > 0:
                    return True
            finally:
                c.close()
        except Exception:                  # noqa: BLE001 - 查不到继续查 op_log
            pass
        return self.has_operation("nav:close", day) or \
            self.has_operation("rq-nav", day)   # 与 ledger.NAV_BIZ_PREFIX 同值

    def has_operation(self, action: str, day: str) -> bool:
        """某业务日是否已记录某类操作（每日一次快照的幂等标记）。

        `day` 是**业务日期**（例如补记历史日、单测显式指定），而 `timestamp`
        永远是写入时刻的当前时间，两者可能不是同一天。所以幂等匹配取并集：

        1. `timestamp` 的日期 == day（正常当天写入，兼容旧数据）；
        2. `result` JSON 里的 `date` == day（跨日补记，`nav:close` 写的就是它）。

        只按 `timestamp` 匹配会让“day 不是今天”的写入永远查不到，重复记 NAV
        （Issue #2：跨日必现，还阻断母项目 gate）。
        """
        import json as _json

        with self._connect() as conn:
            rows = conn.execute(
                "SELECT timestamp, result FROM op_log WHERE action = ?", (action,)
            ).fetchall()
        for ts, result in rows:
            if str(ts or "")[:10] == day:
                return True
            if not result:
                continue
            try:
                data = _json.loads(result)
            except (TypeError, ValueError):
                continue
            if isinstance(data, dict) and str(data.get("date") or "") == day:
                return True
        return False

    def log_operation(
        self,
        action: str,
        params: Optional[dict] = None,
        ok: bool = True,
        result: Optional[dict] = None,
        cash_after: Optional[float] = None,
        total_value_after: Optional[float] = None,
    ) -> None:
        """记录一次 AI/CLI 操作流水（供仪表盘展示）。"""
        import json as _json

        with self._connect() as conn:
            conn.execute(
                """INSERT INTO op_log (timestamp, action, params, ok, result,
                                       cash_after, total_value_after)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (datetime.now().isoformat(), action,
                 _json.dumps(params, ensure_ascii=False, default=str) if params else None,
                 1 if ok else 0,
                 _json.dumps(result, ensure_ascii=False, default=str) if result else None,
                 cash_after, total_value_after),
            )

    def has_op_with(self, action: str, needle: str) -> bool:
        """某类流水里是否已出现包含 `needle` 的行（params 或 result，全表按 action 查）。

        给新线落账的幂等判定用：**不能**用 `get_op_log(N)` 的窗口扫描——
        面板高频问答会把目标行挤出最近 N 条，查不到就重复落账，
        重复成交比漏记更致命（见 `get_op_log_day` 同款教训）。
        """
        esc = str(needle).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM op_log WHERE action = ? "
                "AND (params LIKE ? ESCAPE '\\' OR result LIKE ? ESCAPE '\\') LIMIT 1",
                (action, f"%{esc}%", f"%{esc}%"),
            ).fetchone()
        return bool(row)

    def get_op_log(self, limit: int = 50) -> list[dict]:
        """读取操作流水（倒序）。"""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM op_log ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def get_op_log_day(self, day: str) -> list[dict]:
        """读某日全量流水（YYYY-MM-DD；定时闸用，不受条数窗口限制——
        面板高频问答会把决策记录挤出最近 N 条窗口，曾致同日重复跑）。"""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM op_log WHERE substr(timestamp, 1, 10) = ? "
                "ORDER BY id DESC", (day,),
            ).fetchall()
        return [dict(r) for r in rows]

    def save_plan(self, plan_date: str, symbols: list[str], plan: dict) -> int:
        """存一条待执行计划（ai:plan），返回 id；同日旧 pending 自动作废。"""
        import json as _json

        with self._connect() as conn:
            conn.execute(
                "UPDATE agent_plans SET status = 'superseded' "
                "WHERE plan_date = ? AND status = 'pending'",
                (plan_date,),
            )
            cur = conn.execute(
                """INSERT INTO agent_plans (plan_date, symbols, plan_json, status, created_at)
                   VALUES (?, ?, ?, 'pending', ?)""",
                (plan_date, ",".join(symbols),
                 _json.dumps(plan, ensure_ascii=False, default=str),
                 datetime.now().isoformat()),
            )
            return int(cur.lastrowid)

    def get_pending_plan(self, plan_date: str) -> Optional[dict]:
        """取某日待执行的计划（无则 None；保留给面板/测试按日查询）。"""
        import json as _json

        with self._connect() as conn:
            row = conn.execute(
                """SELECT * FROM agent_plans WHERE plan_date = ? AND status = 'pending'
                   ORDER BY id DESC LIMIT 1""",
                (plan_date,),
            ).fetchone()
        if not row:
            return None
        d = dict(row)
        try:
            d["plan"] = _json.loads(d["plan_json"])
        except Exception:
            d["plan"] = {}
        return d

    def save_agent_decision(self, *, decision_date: str, plan_id=None,
                            mode: str = "live", from_plan: bool = False,
                            pool_source: str = "config", summary: str = "",
                            actions=None, conditions=None, result=None) -> int:
        """落库一条 AI 决策（供回放/审计）。返回 id。"""
        import json as _json

        with self._connect() as conn:
            cur = conn.execute(
                """INSERT INTO agent_decisions
                   (decision_date, plan_id, mode, from_plan, pool_source, summary,
                    actions_json, conditions_json, result_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (decision_date, plan_id, mode, 1 if from_plan else 0,
                 pool_source, summary,
                 _json.dumps(actions or [], ensure_ascii=False, default=str),
                 _json.dumps(conditions or [], ensure_ascii=False, default=str),
                 _json.dumps(result or {}, ensure_ascii=False, default=str),
                 datetime.now().isoformat()),
            )
            return int(cur.lastrowid)

    def get_agent_decision(self, decision_date: str,
                           plan_id=None) -> Optional[dict]:
        """取某日 AI 决策（供回放）；plan_id 为空取当天最新一条。"""
        import json as _json

        with self._connect() as conn:
            if plan_id is not None:
                row = conn.execute(
                    "SELECT * FROM agent_decisions WHERE decision_date = ? "
                    "AND plan_id = ? ORDER BY id DESC LIMIT 1",
                    (decision_date, plan_id)).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM agent_decisions WHERE decision_date = ? "
                    "ORDER BY id DESC LIMIT 1", (decision_date,)).fetchone()
        if not row:
            return None
        d = dict(row)
        for k in ("actions_json", "conditions_json", "result_json"):
            try:
                d[k.replace("_json", "")] = _json.loads(d.get(k) or ("[]"
                                                                    if k != "result_json"
                                                                    else "{}"))
            except Exception:
                d[k.replace("_json", "")] = [] if k != "result_json" else {}
        return d

    def get_executable_plan(self, day: str,
                            max_age_days: int = 7) -> Optional[dict]:
        """取“今天及更早、最近一条”待执行计划。

        计划在收盘后生成，目标交易日是下一个交易日；所以开盘执行时
        plan_date 可能早于今天。只接受最近 N 天，避免长时间停机后
        把过期计划当成今天的机会。旧 pending 不删除，保留审计痕迹。
        """
        import json as _json
        from datetime import date, timedelta

        earliest = (date.fromisoformat(day[:10])
                    - timedelta(days=max(1, int(max_age_days)))).isoformat()
        with self._connect() as conn:
            row = conn.execute(
                """SELECT * FROM agent_plans
                   WHERE plan_date <= ? AND plan_date >= ? AND status = 'pending'
                   ORDER BY plan_date DESC, id DESC LIMIT 1""",
                (day, earliest),
            ).fetchone()
        if not row:
            return None
        d = dict(row)
        try:
            d["plan"] = _json.loads(d["plan_json"])
        except Exception:
            d["plan"] = {}
        return d

    def mark_plan_done(self, plan_id: int) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE agent_plans SET status = 'done', executed_at = ? WHERE id = ?",
                (datetime.now().isoformat(), plan_id),
            )

    def get_order_history(self, limit: int = 100) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM orders ORDER BY order_id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def get_fill_history(self, limit: int = 100) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM fills ORDER BY fill_id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]
