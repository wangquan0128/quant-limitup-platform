from collections import defaultdict
from datetime import datetime, timezone
from typing import Dict, Optional, Literal
from pydantic import BaseModel, Field

class L2Event(BaseModel):
    """Normalized event model. Map licensed vendor fields into this schema."""
    symbol: str
    event_type: Literal["order", "trade", "cancel"]
    side: Literal["buy", "sell"]
    price: float = Field(gt=0)
    quantity: int = Field(gt=0)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    order_id: Optional[str] = None
    trade_id: Optional[str] = None
    # For trade events: optional aggressor side if vendor exposes it.
    aggressor: Optional[Literal["buy", "sell"]] = None

class L2Snapshot(BaseModel):
    symbol: str
    as_of: datetime
    available: bool = True
    event_count: int = 0
    bid_order_count: int = 0
    ask_order_count: int = 0
    bid_depth_value: float = 0
    ask_depth_value: float = 0
    bid_cancel_qty: int = 0
    ask_cancel_qty: int = 0
    buy_trade_value: float = 0
    sell_trade_value: float = 0
    net_aggressive_value: float = 0
    bid_cancel_ratio: Optional[float] = None
    ask_cancel_ratio: Optional[float] = None
    depth_imbalance: Optional[float] = None
    spread_bps: Optional[float] = None
    limit_up_queue_value: Optional[float] = None
    notes: list[str] = []

class L2BookEngine:
    """
    Lightweight normalized L2 event accumulator.
    It is NOT an exchange matching engine and does not infer hidden queue priority.
    Feed-specific sequence handling, snapshots, replay and reconnect belong in adapters.
    """
    def __init__(self):
        self.orders: Dict[str, dict] = {}
        self.stats = defaultdict(lambda: {
            "event_count": 0, "bid_cancel_qty": 0, "ask_cancel_qty": 0,
            "buy_trade_value": 0.0, "sell_trade_value": 0.0,
            "bid_added_qty": 0, "ask_added_qty": 0,
        })
        self.last_event_time: Dict[str, datetime] = {}
        self.last_trade_price: Dict[str, float] = {}

    def ingest(self, event: L2Event) -> None:
        s = self.stats[event.symbol]
        s["event_count"] += 1
        self.last_event_time[event.symbol] = event.timestamp
        if event.event_type == "order":
            if not event.order_id:
                raise ValueError("order event requires order_id")
            self.orders[event.order_id] = {
                "symbol": event.symbol, "side": event.side,
                "price": event.price, "remaining": event.quantity,
                "original": event.quantity,
            }
            s["bid_added_qty" if event.side == "buy" else "ask_added_qty"] += event.quantity
        elif event.event_type == "cancel":
            if event.order_id and event.order_id in self.orders:
                order = self.orders[event.order_id]
                if order["symbol"] == event.symbol:
                    cancelled = min(event.quantity, order["remaining"])
                    order["remaining"] -= cancelled
                    s["bid_cancel_qty" if order["side"] == "buy" else "ask_cancel_qty"] += cancelled
            else:
                # Aggregate cancel messages without an order reference are retained as
                # observed volume but cannot be assigned to a specific book order.
                s["bid_cancel_qty" if event.side == "buy" else "ask_cancel_qty"] += event.quantity
        elif event.event_type == "trade":
            value = event.price * event.quantity
            aggressor = event.aggressor or event.side
            s["buy_trade_value" if aggressor == "buy" else "sell_trade_value"] += value
            self.last_trade_price[event.symbol] = event.price
            # A trade may consume resting liquidity. Exact order-level matching needs
            # the vendor's execution/order references and is deliberately not guessed.

    def snapshot(self, symbol: str, best_bid: Optional[float] = None,
                 best_ask: Optional[float] = None, limit_up: Optional[float] = None) -> L2Snapshot:
        s = self.stats[symbol]
        bid_count = ask_count = 0
        bid_value = ask_value = queue_value = 0.0
        for order in self.orders.values():
            if order["symbol"] != symbol or order["remaining"] <= 0:
                continue
            value = order["price"] * order["remaining"]
            if order["side"] == "buy":
                bid_count += 1
                bid_value += value
                if limit_up and order["price"] >= limit_up * 0.999:
                    queue_value += value
            else:
                ask_count += 1
                ask_value += value
        total_depth = bid_value + ask_value
        imbalance = ((bid_value - ask_value) / total_depth) if total_depth else None
        spread = None
        if best_bid and best_ask and best_bid > 0:
            mid = (best_bid + best_ask) / 2
            spread = ((best_ask - best_bid) / mid) * 10000 if mid else None
        bid_base = s["bid_added_qty"] + s["bid_cancel_qty"]
        ask_base = s["ask_added_qty"] + s["ask_cancel_qty"]
        bid_cancel_ratio = s["bid_cancel_qty"] / bid_base if bid_base else None
        ask_cancel_ratio = s["ask_cancel_qty"] / ask_base if ask_base else None
        notes = []
        if s["event_count"] == 0:
            notes.append("尚无逐笔事件")
        notes.append("撤单率仅基于当前已接收事件口径；需按供应商协议校准。")
        notes.append("盘口深度为本进程接收的订单事件聚合值，不代表完整交易所队列。")
        return L2Snapshot(
            symbol=symbol, as_of=self.last_event_time.get(symbol, datetime.now(timezone.utc)),
            event_count=s["event_count"], bid_order_count=bid_count, ask_order_count=ask_count,
            bid_depth_value=bid_value, ask_depth_value=ask_value,
            bid_cancel_qty=s["bid_cancel_qty"], ask_cancel_qty=s["ask_cancel_qty"],
            buy_trade_value=s["buy_trade_value"], sell_trade_value=s["sell_trade_value"],
            net_aggressive_value=s["buy_trade_value"] - s["sell_trade_value"],
            bid_cancel_ratio=bid_cancel_ratio, ask_cancel_ratio=ask_cancel_ratio,
            depth_imbalance=imbalance, spread_bps=spread,
            limit_up_queue_value=queue_value if limit_up else None, notes=notes
        )
