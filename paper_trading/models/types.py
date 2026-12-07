"""核心数据类型定义。"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, Optional


class OrderStatus(Enum):
    PENDING = "pending"
    FILLED = "filled"
    PARTIALLY_FILLED = "partially_filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


class OrderType(Enum):
    MARKET = "market"
    LIMIT = "limit"


class SignalType(Enum):
    BUY = 1
    SELL = -1
    HOLD = 0


@dataclass
class Bar:
    """单根K线数据。"""
    symbol: str
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: int
    turn: float = 0.0  # 换手率
    amount: Optional[float] = None   # 成交额（元）；raw 口径才有，qfq 序列历史上常缺
    adjust: Optional[str] = None     # 口径标签：'raw' | 'qfq' | 'hfq'（T31 G-T13-1）


@dataclass
class Order:
    """挂单。"""
    symbol: str
    direction: int  # 1=买入, -1=卖出
    volume: int
    order_type: OrderType
    limit_price: Optional[float] = None
    status: OrderStatus = OrderStatus.PENDING
    filled_volume: int = 0
    filled_price: float = 0.0
    commission: float = 0.0
    stamp_duty: float = 0.0
    transfer_fee: float = 0.0
    created_at: datetime = field(default_factory=datetime.now)
    filled_at: Optional[datetime] = None
    order_id: Optional[int] = None
    # A股撮合参考价（可选，有则做涨跌停/high-low检查）
    prev_close: Optional[float] = None
    ref_high: Optional[float] = None
    ref_low: Optional[float] = None
    # 撮合细化 v1（可选）：当日成交量 / 参考收盘，用于成交量参与率与一字板判定
    ref_volume: Optional[int] = None
    ref_close: Optional[float] = None
    # 最近一次拒因（审计/测试；落库仍以 op_log/orders 既有字段为准）
    reason: Optional[str] = None
    # G3-1b：策略归属（agent 的 strategy / rule:<id> / cond:<id>）；
    # 历史空值回退 strategy_alloc_pos 近似归因。
    strategy: str = ""


@dataclass
class Fill:
    """成交记录。"""
    order_id: int
    symbol: str
    direction: int
    volume: int
    price: float
    commission: float
    stamp_duty: float
    transfer_fee: float
    timestamp: datetime = field(default_factory=datetime.now)
    fill_id: Optional[int] = None


@dataclass
class Position:
    """持仓。"""
    symbol: str
    total_volume: int
    available_volume: int  # T+1: 当天买入当天不可用
    avg_cost: float
    last_update: datetime
    entry_day: str = ""     # 建仓日 YYYY-MM-DD（time_stop 用；旧库迁移时回填）
    peak_price: float = 0.0  # 持仓期间最高价（trailing_stop 用；盘中落库）


@dataclass
class Signal:
    """策略信号。"""
    symbol: str
    direction: SignalType
    volume: int
    price: Optional[float] = None
    reason: str = ""


@dataclass
class AccountSnapshot:
    """账户快照（NAV历史）。"""
    timestamp: datetime
    cash: float
    market_value: float
    total_value: float
    available_cash: float
    pnl: float
    pnl_pct: float


@dataclass
class TradingConfig:
    """交易配置。"""
    commission_rate: float = 0.00025  # 佣金率 0.025%
    commission_min: float = 5.0       # 单笔最低佣金
    stamp_duty_rate: float = 0.0005   # 印花税 0.05%（卖出单边）
    transfer_fee_rate: float = 0.00001  # 过户费 0.001%
    slippage_fixed: float = 0.01      # 固定滑点（元）
    slippage_pct: float = 0.001       # 百分比滑点（0.1%）
    use_slippage_pct: bool = False    # 是否使用百分比滑点
    initial_cash: float = 1_000_000.0  # 初始资金 100万
    holidays: tuple = ()              # 额外节假日 YYYY-MM-DD 列表（交易日历用）
    # 撮合细化 v1：单笔买入最多占当日成交量的比例；0=关闭（默认，行为不变）
    max_volume_participation: float = 0.0
    # 影子统计：按该比例记录“本应拒”的买入，但不实际拒；0=关闭
    max_volume_participation_shadow: float = 0.0
