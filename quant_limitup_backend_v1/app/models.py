from datetime import datetime
from enum import Enum
from typing import Optional, List, Dict
from pydantic import BaseModel, Field

class TradingMode(str, Enum):
    PAPER = "paper"
    LIVE = "live"

class StrategyName(str, Enum):
    FIRST_LIMIT = "first_limit"
    SECOND_BOARD = "second_board"
    LEADER = "leader"
    RESEAL = "reseal"
    AUCTION = "auction"
    WEAK_TO_STRONG = "weak_to_strong"

class Quote(BaseModel):
    symbol: str
    name: str = ""
    exchange: str = ""
    timestamp: datetime = Field(default_factory=datetime.now)
    last: float
    prev_close: float
    open: Optional[float] = None
    high: Optional[float] = None
    low: Optional[float] = None
    volume: int = 0
    amount: float = 0
    turnover_rate: Optional[float] = None
    bid1: Optional[float] = None
    bid1_size: Optional[int] = None
    ask1: Optional[float] = None
    ask1_size: Optional[int] = None
    limit_up: Optional[float] = None
    limit_down: Optional[float] = None
    board_count: int = 0
    sector: str = ""
    auction_amount: Optional[float] = None
    auction_change_pct: Optional[float] = None
    l2_available: bool = False
    l2_bid_orders: Optional[int] = None
    l2_ask_orders: Optional[int] = None
    l2_cancel_buy: Optional[int] = None
    l2_cancel_sell: Optional[int] = None
    l2_net_order_value: Optional[float] = None
    is_st: bool = False
    is_suspended: bool = False

    @property
    def change_pct(self) -> float:
        if not self.prev_close:
            return 0.0
        return (self.last / self.prev_close - 1) * 100

class Signal(BaseModel):
    id: str
    symbol: str
    name: str
    strategy: StrategyName
    score: float
    reason: List[str]
    created_at: datetime = Field(default_factory=datetime.now)
    mode: TradingMode = TradingMode.PAPER
    status: str = "watch"
    data_quality: str = "demo"

class OrderRequest(BaseModel):
    symbol: str
    side: str = Field(pattern="^(buy|sell)$")
    quantity: int = Field(gt=0)
    price: float = Field(gt=0)
    mode: TradingMode = TradingMode.PAPER
    strategy: Optional[StrategyName] = None

class Order(BaseModel):
    id: str
    symbol: str
    side: str
    quantity: int
    price: float
    status: str
    mode: TradingMode
    created_at: datetime = Field(default_factory=datetime.now)
    note: str = ""

class StrategyConfig(BaseModel):
    enabled: bool = True
    min_amount: float = 30_000_000
    min_turnover: float = 2.0
    min_score: float = 60
    max_position_pct: float = 10.0

class RiskConfig(BaseModel):
    max_single_order_pct: float = 10.0
    max_single_stock_pct: float = 20.0
    max_daily_orders: int = 20
    allow_live_orders: bool = False
