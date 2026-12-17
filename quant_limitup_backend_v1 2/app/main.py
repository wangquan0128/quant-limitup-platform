from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from pathlib import Path
import base64
import binascii
import hmac
import os
from starlette.responses import Response
from fastapi.middleware.cors import CORSMiddleware
from .models import OrderRequest, StrategyConfig, RiskConfig
from .providers import DemoMarketDataProvider
from .strategies import evaluate_quote
from .trading import PaperBroker
from .l2_engine import L2BookEngine, L2Event
from .limitup_scoring import score_limitup
from .sentiment import classify_market, LimitUpMonitorItem

app = FastAPI(title="A股量化打板平台 API", version="1.3.0",
              description="V1 backend scaffold. Demo data only; live trading disabled.")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:3000","http://127.0.0.1:3000"],
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

# Public deployment protection: HTTP Basic Auth for the UI and every API route.
# /health stays public for Render health checks. Credentials are supplied only
# through environment variables; never commit them to the repository.
@app.middleware("http")
async def require_web_login(request: Request, call_next):
    if request.url.path == "/health" or os.getenv("APP_ENV", "development") == "development":
        return await call_next(request)

    username = os.getenv("APP_USERNAME", "")
    password = os.getenv("APP_PASSWORD", "")
    if not username or not password:
        return Response("Service authentication is not configured.", status_code=503)

    header = request.headers.get("authorization", "")
    valid = False
    if header.startswith("Basic "):
        try:
            decoded = base64.b64decode(header[6:], validate=True).decode("utf-8")
            supplied_user, supplied_password = decoded.split(":", 1)
            valid = (hmac.compare_digest(supplied_user, username) and
                     hmac.compare_digest(supplied_password, password))
        except (ValueError, UnicodeDecodeError, binascii.Error):
            valid = False
    if not valid:
        return Response(
            "Authentication required.", status_code=401,
            headers={"WWW-Authenticate": 'Basic realm="Quant LimitUp", charset="UTF-8"',
                     "Cache-Control": "no-store"}
        )
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response
app.mount("/ui", StaticFiles(directory=Path(__file__).resolve().parent.parent / "web", html=True), name="ui")
provider = DemoMarketDataProvider()
broker = PaperBroker()
strategy_config = StrategyConfig()
risk_config = RiskConfig()
l2_engine = L2BookEngine()

@app.get("/health")
async def health():
    return {"status":"ok","version":"1.3.0","market_data":"demo","live_trading_enabled":False}

@app.get("/api/v1/market/quotes")
async def quotes():
    data = await provider.get_quotes()
    return {"source":"DEMO_NOT_LIVE","items":[q.model_dump() for q in data]}

@app.get("/api/v1/market/quotes/{symbol}")
async def quote(symbol: str):
    q = await provider.get_quote(symbol)
    if not q:
        raise HTTPException(404, "symbol not found")
    return {"source":"DEMO_NOT_LIVE","item":q.model_dump()}

@app.get("/api/v1/strategies/signals")
async def signals():
    quotes = await provider.get_quotes()
    found = []
    for q in quotes:
        found.extend(evaluate_quote(q, strategy_config))
    return {"source":"DEMO_NOT_LIVE","items":[s.model_dump() for s in found]}

@app.get("/api/v1/strategies/config")
async def get_strategy_config():
    return strategy_config.model_dump()

@app.put("/api/v1/strategies/config")
async def put_strategy_config(config: StrategyConfig):
    global strategy_config
    strategy_config = config
    return strategy_config.model_dump()

@app.get("/api/v1/risk/config")
async def get_risk_config():
    return risk_config.model_dump()

@app.post("/api/v1/orders")
async def submit_order(req: OrderRequest):
    # Deliberately paper-only. No live adapter is imported or invoked here.
    quote = await provider.get_quote(req.symbol)
    if not quote:
        raise HTTPException(404, "symbol not found in current provider")
    try:
        order = broker.submit(req, risk_config, quote)
        return order.model_dump()
    except PermissionError as e:
        raise HTTPException(403, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))

@app.get("/api/v1/orders")
async def orders():
    return [o.model_dump() for o in broker.orders]

@app.delete("/api/v1/orders/{order_id}")
async def cancel_order(order_id: str):
    try:
        return broker.cancel(order_id).model_dump()
    except KeyError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(409, str(e))

@app.get("/api/v1/account")
async def paper_account():
    quotes = await provider.get_quotes()
    return broker.account(quotes)

@app.get("/api/v1/positions")
async def paper_positions():
    return broker.account(await provider.get_quotes())["positions"]

@app.get("/api/v1/fills")
async def paper_fills():
    return broker.fills

@app.post("/api/v1/paper/match")
async def paper_match():
    # Uses only current demo/provider quotes and a conservative top-of-book rule.
    fills = broker.match(await provider.get_quotes())
    return {"source": "PAPER_MATCH_ONLY", "new_fills": fills,
            "note": "简化模拟撮合，不代表真实交易所排队、成交或可成交性。"}

@app.get("/api/v1/paper/review")
async def paper_review():
    return broker.review(await provider.get_quotes())

@app.get("/api/v1/auction/status")
async def auction_status():
    return {"available": False, "source": "NOT_CONFIGURED",
            "message": "尚未接入具备授权的实时竞价数据源；竞价选股策略当前只保留接口，不生成实时竞价信号。"}


@app.get("/api/v1/l2/snapshot/{symbol}")
async def l2_snapshot(symbol: str):
    q = await provider.get_quote(symbol)
    if not q:
        raise HTTPException(404, "symbol not found")
    snap = l2_engine.snapshot(symbol, best_bid=q.bid1, best_ask=q.ask1, limit_up=q.limit_up)
    return {"source":"NORMALIZED_L2_EVENTS","item":snap.model_dump()}

@app.post("/api/v1/l2/events")
async def ingest_l2_event(event: L2Event):
    # Development/test ingestion only. Production feed adapters must authenticate
    # vendor connections and call the engine internally, not expose an open ingest API.
    import os
    if os.getenv("APP_ENV", "development") != "development":
        raise HTTPException(403, "Direct L2 event ingestion is disabled outside development.")
    try:
        l2_engine.ingest(event)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    return {"accepted": True, "symbol": event.symbol, "event_type": event.event_type}

@app.get("/api/v1/quality")
async def all_quality_scores():
    quotes = await provider.get_quotes()
    items = []
    for q in quotes:
        snap = l2_engine.snapshot(q.symbol, best_bid=q.bid1, best_ask=q.ask1, limit_up=q.limit_up)
        items.append(score_limitup(q, snap).model_dump())
    return {"source":"DEMO_QUOTES_PLUS_OBSERVED_L2","items":items}

@app.get("/api/v1/quality/{symbol}")
async def quality_score(symbol: str):
    q = await provider.get_quote(symbol)
    if not q:
        raise HTTPException(404, "symbol not found")
    snap = l2_engine.snapshot(symbol, best_bid=q.bid1, best_ask=q.ask1, limit_up=q.limit_up)
    return {"source":"DEMO_QUOTES_PLUS_OBSERVED_L2",
            "score":score_limitup(q, snap).model_dump(),
            "l2":snap.model_dump()}


@app.get("/api/v1/market/sentiment")
async def market_sentiment():
    quotes = await provider.get_quotes()
    return {"source":"DEMO_NOT_LIVE", "item":classify_market(quotes).model_dump()}

@app.get("/api/v1/market/limitup-monitor")
async def limitup_monitor():
    quotes = await provider.get_quotes()
    items = []
    for q in quotes:
        if q.is_st or q.is_suspended or not q.limit_up:
            continue
        at_limit = q.last >= q.limit_up * 0.999
        near_limit = q.last >= q.limit_up * 0.985
        if not near_limit:
            continue
        snap = l2_engine.snapshot(q.symbol, best_bid=q.bid1, best_ask=q.ask1, limit_up=q.limit_up)
        quality = score_limitup(q, snap)
        signals = evaluate_quote(q, strategy_config)
        items.append(LimitUpMonitorItem(
            symbol=q.symbol, name=q.name, change_pct=round(q.change_pct,2),
            amount=q.amount, turnover_rate=q.turnover_rate, board_count=q.board_count,
            sector=q.sector, at_limit=at_limit, near_limit=near_limit,
            quality_score=quality.total_score, quality_grade=quality.grade,
            confidence=quality.confidence,
            strategy_tags=sorted({s.strategy.value for s in signals}),
            warnings=quality.warnings
        ).model_dump())
    items.sort(key=lambda x: (x["quality_score"], x["amount"]), reverse=True)
    return {"source":"DEMO_NOT_LIVE", "count":len(items), "items":items}

@app.get("/api/v1/market/overview")
async def market_overview():
    quotes = await provider.get_quotes()
    sentiment = classify_market(quotes)
    limitup = await limitup_monitor()
    signal_result = await signals()
    return {
        "source":"DEMO_NOT_LIVE",
        "sentiment":sentiment.model_dump(),
        "limitup_count":limitup["count"],
        "candidate_count":len(signal_result["items"]),
        "l2_symbols_with_events":sum(1 for q in quotes if l2_engine.snapshot(q.symbol).event_count > 0),
        "live_trading_enabled":False
    }
