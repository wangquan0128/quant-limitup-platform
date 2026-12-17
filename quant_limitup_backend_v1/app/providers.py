from abc import ABC, abstractmethod
from datetime import datetime
from typing import List
from .models import Quote

class MarketDataProvider(ABC):
    """Provider contract. Production adapters must use a licensed feed."""
    @abstractmethod
    async def get_quotes(self) -> List[Quote]: ...

    @abstractmethod
    async def get_quote(self, symbol: str) -> Quote | None: ...

class DemoMarketDataProvider(MarketDataProvider):
    """Clearly labelled deterministic demo data; never represents live prices."""
    def __init__(self):
        self._quotes = [
            Quote(symbol="600000.SH", name="浦发银行", exchange="SSE", last=10.82,
                  prev_close=9.84, open=10.10, high=10.82, low=10.02,
                  volume=128000000, amount=1320000000, turnover_rate=3.2,
                  bid1=10.82, bid1_size=125000, ask1=10.83, ask1_size=200,
                  limit_up=10.82, board_count=1, sector="银行", l2_available=False),
            Quote(symbol="000001.SZ", name="平安银行", exchange="SZSE", last=11.24,
                  prev_close=10.22, open=10.55, high=11.24, low=10.48,
                  volume=98000000, amount=1080000000, turnover_rate=4.1,
                  bid1=11.24, bid1_size=76000, ask1=11.25, ask1_size=100,
                  limit_up=11.24, board_count=2, sector="银行", l2_available=False),
            Quote(symbol="300750.SZ", name="宁德时代", exchange="SZSE", last=192.60,
                  prev_close=190.00, open=191.10, high=194.00, low=190.80,
                  volume=18000000, amount=3460000000, turnover_rate=1.8,
                  bid1=192.59, bid1_size=800, ask1=192.60, ask1_size=600,
                  limit_up=209.00, board_count=0, sector="电池", l2_available=False),
            Quote(symbol="002594.SZ", name="比亚迪", exchange="SZSE", last=235.00,
                  prev_close=230.00, open=232.0, high=238.0, low=231.0,
                  volume=22000000, amount=5150000000, turnover_rate=2.7,
                  bid1=234.99, bid1_size=1000, ask1=235.00, ask1_size=900,
                  limit_up=253.0, board_count=0, sector="汽车", l2_available=False),
        ]

    async def get_quotes(self):
        return self._quotes

    async def get_quote(self, symbol: str):
        return next((q for q in self._quotes if q.symbol == symbol), None)

class XtQuantProvider(MarketDataProvider):
    """
    Integration seam for a licensed broker/QMT miniQMT connection.
    Install the broker-provided xtquant runtime on the supported Windows host,
    obtain the required market-data entitlement, then implement subscriptions here.
    """
    async def get_quotes(self):
        raise NotImplementedError("QMT/xtquant adapter not configured; use demo provider.")
    async def get_quote(self, symbol: str):
        raise NotImplementedError("QMT/xtquant adapter not configured; use demo provider.")
