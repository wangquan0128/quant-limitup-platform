"""In-memory A-share paper broker. This module never sends broker/exchange orders."""
from __future__ import annotations
from datetime import datetime, date
from typing import Dict, List
from uuid import uuid4
from .models import OrderRequest, Order, TradingMode, RiskConfig, Quote

INITIAL_CASH = 100_000.0

class PaperBroker:
    def __init__(self, initial_cash: float = INITIAL_CASH):
        self.initial_cash = float(initial_cash)
        self.cash = float(initial_cash)
        self.orders: List[Order] = []
        self.fills: List[dict] = []
        self.realized_pnl = 0.0
        # symbol -> lots; each lot retains its trade date for T+1 sellability
        self.lots: Dict[str, List[dict]] = {}
        self.fee_rate = 0.0003       # illustrative commission, configurable in production
        self.min_commission = 5.0
        self.stamp_duty_rate = 0.0005  # illustrative sell-side stamp duty
        self.transfer_rate = 0.00001

    def _fees(self, side: str, notional: float) -> float:
        commission = max(self.min_commission, notional * self.fee_rate)
        transfer = notional * self.transfer_rate
        stamp = notional * self.stamp_duty_rate if side == "sell" else 0.0
        return round(commission + transfer + stamp, 2)

    def sellable_qty(self, symbol: str, on_date: date | None = None) -> int:
        today = on_date or date.today()
        return sum(int(x["quantity"]) for x in self.lots.get(symbol, [])
                   if x["trade_date"] < today)

    def position_rows(self) -> list[dict]:
        rows = []
        for symbol, lots in self.lots.items():
            qty = sum(int(x["quantity"]) for x in lots)
            if qty:
                cost = sum(float(x["price"]) * int(x["quantity"]) for x in lots) / qty
                rows.append({"symbol": symbol, "quantity": qty, "sellable_quantity": self.sellable_qty(symbol),
                             "frozen_quantity": qty - self.sellable_qty(symbol), "average_cost": round(cost, 4)})
        return rows

    def submit(self, req: OrderRequest, risk: RiskConfig, quote: Quote) -> Order:
        if req.mode == TradingMode.LIVE:
            raise PermissionError("实盘交易已禁用；此服务只接受本地模拟委托。")
        today_orders = sum(1 for o in self.orders if o.created_at.date() == date.today())
        if today_orders >= risk.max_daily_orders:
            raise ValueError("已达到模拟账户当日委托数量上限。")
        if quote.is_suspended:
            raise ValueError("停牌证券不可委托。")
        if req.quantity % 100 != 0:
            raise ValueError("当前模拟规则要求委托数量为100股整数倍。")
        if abs(req.price * 100 - round(req.price * 100)) > 1e-6:
            raise ValueError("普通A股模拟委托价格最小变动单位为0.01元。")
        if quote.limit_up is not None and req.price > quote.limit_up + 0.001:
            raise ValueError("委托价格超过涨停价。")
        if quote.limit_down is not None and req.price < quote.limit_down - 0.001:
            raise ValueError("委托价格低于跌停价。")
        if req.side == "buy":
            notional = req.price * req.quantity
            held_market_value = 0.0
            for held_symbol, held_lots in self.lots.items():
                held_qty = sum(int(x["quantity"]) for x in held_lots)
                if held_symbol == req.symbol:
                    held_market_value += quote.last * held_qty
                else:
                    held_market_value += sum(float(x["price"]) * int(x["quantity"]) for x in held_lots)
            equity = max(0.0, self.cash + held_market_value)
            if notional > equity * risk.max_single_order_pct / 100:
                raise ValueError(f"单笔委托超过风险限额（{risk.max_single_order_pct:.1f}%账户权益）。")
            held_qty = sum(int(x["quantity"]) for x in self.lots.get(req.symbol, []))
            current_value = held_qty * quote.last
            if current_value + notional > equity * risk.max_single_stock_pct / 100:
                raise ValueError(f"该证券买入后将超过单票仓位上限（{risk.max_single_stock_pct:.1f}%账户权益）。")
            estimated = notional + self._fees("buy", notional)
            if estimated > self.cash:
                raise ValueError(f"可用资金不足：预计需要{estimated:.2f}元，当前现金{self.cash:.2f}元。")
        else:
            reserved = sum(max(0, o.quantity - sum(f["quantity"] for f in self.fills if f["order_id"] == o.id))
                           for o in self.orders if o.symbol == req.symbol and o.side == "sell"
                           and o.status in ("pending", "partially_filled"))
            available_to_sell = max(0, self.sellable_qty(req.symbol) - reserved)
            if req.quantity > available_to_sell:
                raise ValueError(f"可卖数量不足（T+1及未完成卖单冻结）：当前可用{available_to_sell}股。")
        order = Order(id=str(uuid4()), symbol=req.symbol, side=req.side, quantity=req.quantity,
                      price=req.price, status="pending", mode=TradingMode.PAPER,
                      note="本地模拟委托；未向交易所或券商发送订单。")
        self.orders.append(order)
        return order

    def cancel(self, order_id: str) -> Order:
        order = next((o for o in self.orders if o.id == order_id), None)
        if not order:
            raise KeyError("委托不存在")
        if order.status not in ("pending", "partially_filled"):
            raise ValueError("只有未完成的模拟委托可以撤单。")
        order.status = "cancelled"
        return order

    def match(self, quotes: list[Quote]) -> list[dict]:
        """Conservative quote-based paper matching; not an exchange queue simulator."""
        qmap = {q.symbol: q for q in quotes}
        new_fills = []
        depth_remaining = {}
        for order in self.orders:
            if order.status not in ("pending", "partially_filled"):
                continue
            q = qmap.get(order.symbol)
            if not q or q.is_suspended:
                continue
            if order.side == "buy":
                executable = q.ask1 is not None and q.ask1 <= order.price
                depth_key = (order.symbol, "ask")
                if depth_key not in depth_remaining:
                    depth_remaining[depth_key] = q.ask1_size or 0
                available = depth_remaining[depth_key]
                fill_price = q.ask1
            else:
                executable = q.bid1 is not None and q.bid1 >= order.price
                depth_key = (order.symbol, "bid")
                if depth_key not in depth_remaining:
                    depth_remaining[depth_key] = q.bid1_size or 0
                available = depth_remaining[depth_key]
                fill_price = q.bid1
            if not executable or available <= 0:
                continue
            already = sum(f["quantity"] for f in self.fills if f["order_id"] == order.id)
            remaining = order.quantity - already
            qty = min(remaining, int(available))
            qty = qty // 100 * 100
            if qty <= 0:
                continue
            depth_remaining[depth_key] -= qty
            notional = float(fill_price) * qty
            fees = self._fees(order.side, notional)
            if order.side == "buy":
                total = notional + fees
                if total > self.cash:
                    continue
                self.cash -= total
                self.lots.setdefault(order.symbol, []).append({"quantity": qty, "price": float(fill_price), "trade_date": date.today()})
            else:
                cost_basis = self._consume_sellable(order.symbol, qty)
                self.cash += notional - fees
                self.realized_pnl += notional - fees - cost_basis
            fill = {"id": str(uuid4()), "order_id": order.id, "symbol": order.symbol,
                    "side": order.side, "quantity": qty, "price": float(fill_price),
                    "notional": round(notional, 2), "fees_estimated": fees,
                    "filled_at": datetime.now().isoformat(timespec="seconds")}
            self.fills.append(fill)
            new_fills.append(fill)
            total_filled = already + qty
            order.status = "filled" if total_filled >= order.quantity else "partially_filled"
        return new_fills

    def _consume_sellable(self, symbol: str, qty: int):
        today = date.today()
        lots = self.lots.get(symbol, [])
        remaining = qty
        cost_basis = 0.0
        for lot in lots:
            if lot["trade_date"] >= today or remaining <= 0:
                continue
            take = min(remaining, int(lot["quantity"]))
            lot["quantity"] -= take
            cost_basis += take * float(lot["price"])
            remaining -= take
        self.lots[symbol] = [x for x in lots if x["quantity"] > 0]
        if remaining:
            raise ValueError("T+1可卖数量不足")
        return cost_basis

    def account(self, quotes: list[Quote]) -> dict:
        qmap = {q.symbol: q for q in quotes}
        positions = []
        market_value = 0.0
        for row in self.position_rows():
            q = qmap.get(row["symbol"])
            last = q.last if q else row["average_cost"]
            mv = last * row["quantity"]
            market_value += mv
            positions.append({**row, "last_price": last, "market_value": round(mv, 2),
                              "unrealized_pnl": round(mv - row["average_cost"] * row["quantity"], 2),
                              "quote_source": "DEMO_NOT_LIVE" if q else "COST_FALLBACK"})
        equity = self.cash + market_value
        return {"mode": "paper", "initial_cash": self.initial_cash, "cash": round(self.cash, 2),
                "market_value": round(market_value, 2), "equity": round(equity, 2),
                "realized_pnl": round(self.realized_pnl, 2),
                "total_pnl": round(equity - self.initial_cash, 2), "position_count": len(positions),
                "positions": positions, "live_trading_enabled": False,
                "fee_model": "illustrative_estimate_only"}

    def review(self, quotes: list[Quote]) -> dict:
        account = self.account(quotes)
        filled_orders = [o for o in self.orders if o.status in ("filled", "partially_filled")]
        return {"source": "PAPER_ACCOUNT_ONLY", "account": account,
                "order_count": len(self.orders), "filled_order_count": len(filled_orders),
                "fill_count": len(self.fills), "fills": self.fills,
                "warning": "样本为本地模拟记录；未实现队列优先级、真实滑点及交易所撮合，样本不足时统计不具备策略评估意义。"}
