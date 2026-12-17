from typing import Optional
from pydantic import BaseModel
from .models import Quote
from .l2_engine import L2Snapshot

class ScoreComponent(BaseModel):
    name: str
    score: float
    weight: float
    evidence: str
    available: bool = True

class LimitUpQuality(BaseModel):
    symbol: str
    name: str
    total_score: float
    grade: str
    confidence: str
    components: list[ScoreComponent]
    warnings: list[str]
    l2_used: bool

def _clamp(v: float) -> float:
    return max(0.0, min(100.0, v))

def score_limitup(q: Quote, l2: Optional[L2Snapshot] = None) -> LimitUpQuality:
    """Explainable heuristic score. Research aid only; not a return prediction."""
    warnings = []
    pct = q.change_pct
    at_limit = q.limit_up is not None and q.last >= q.limit_up * 0.999
    near_limit = q.limit_up is not None and q.last >= q.limit_up * 0.985

    # Base dimensions are deliberately transparent and bounded.
    price_score = 100 if at_limit else (65 if near_limit else _clamp(pct / 10 * 55))
    amount_score = _clamp((q.amount / 100_000_000) * 12)
    turnover = q.turnover_rate or 0
    turnover_score = 80 if 3 <= turnover <= 15 else (55 if turnover > 0 else 0)
    board_score = 75 if q.board_count == 1 else (68 if q.board_count == 2 else (55 if q.board_count >= 3 else 60))
    sector_score = 60 if q.sector else 35

    comps = [
        ScoreComponent(name="价格强度", score=price_score, weight=0.20,
                       evidence=f"涨幅 {pct:.2f}%；" + ("接近/触及涨停价" if near_limit else "尚未接近涨停价")),
        ScoreComponent(name="成交活跃度", score=amount_score, weight=0.15,
                       evidence=f"成交额 {q.amount/1e8:.2f} 亿元"),
        ScoreComponent(name="换手质量", score=turnover_score, weight=0.10,
                       evidence=f"换手率 {turnover:.2f}%"),
        ScoreComponent(name="连板结构", score=board_score, weight=0.10,
                       evidence=f"连板计数 {q.board_count}"),
        ScoreComponent(name="板块信息", score=sector_score, weight=0.10,
                       evidence=f"板块：{q.sector or '缺失'}"),
    ]

    l2_available = bool(l2 and l2.available and l2.event_count > 0)
    if l2_available:
        imbalance = l2.depth_imbalance
        depth_score = _clamp(50 + (imbalance or 0) * 50)
        flow_scale = max(l2.buy_trade_value + l2.sell_trade_value, 1)
        flow_score = _clamp(50 + 50 * l2.net_aggressive_value / flow_scale)
        cancel_ratio = l2.bid_cancel_ratio
        cancel_score = 55 if cancel_ratio is None else _clamp(100 - cancel_ratio * 150)
        queue_value = l2.limit_up_queue_value or 0
        queue_score = _clamp(queue_value / 10_000_000 * 20) if q.limit_up else 50
        comps.extend([
            ScoreComponent(name="盘口深度平衡", score=depth_score, weight=0.15,
                           evidence=f"买卖深度不平衡度 {imbalance if imbalance is not None else '不可用'}"),
            ScoreComponent(name="主动成交净流", score=flow_score, weight=0.10,
                           evidence=f"主动买卖净额 {l2.net_aggressive_value/1e6:.2f} 百万元"),
            ScoreComponent(name="买单撤单稳定性", score=cancel_score, weight=0.05,
                           evidence=f"买单撤单率 {cancel_ratio if cancel_ratio is not None else '不可用'}"),
            ScoreComponent(name="涨停价排队金额", score=queue_score, weight=0.05,
                           evidence=f"观测到的涨停价买单金额 {queue_value/1e6:.2f} 百万元"),
        ])
    else:
        warnings.append("缺少有效 Level-2 逐笔数据：不对封单、撤单和盘口承接作真实评分。")
        warnings.append("当前评分仅使用行情快照代理指标，置信度降低。")
        comps.extend([
            ScoreComponent(name="盘口深度平衡", score=50, weight=0.15,
                           evidence="Level-2 不可用，未计入有效分数", available=False),
            ScoreComponent(name="主动成交净流", score=50, weight=0.10,
                           evidence="Level-2 不可用，未计入有效分数", available=False),
            ScoreComponent(name="买单撤单稳定性", score=50, weight=0.05,
                           evidence="Level-2 不可用，未计入有效分数", available=False),
            ScoreComponent(name="涨停价排队金额", score=50, weight=0.05,
                           evidence="Level-2 不可用，未计入有效分数", available=False),
        ])

    # Renormalize over actually available dimensions; no missing-data bonus.
    available = [c for c in comps if c.available]
    weight_sum = sum(c.weight for c in available)
    total = sum(c.score * c.weight for c in available) / weight_sum if weight_sum else 0
    # Without L2 cap confidence and score to avoid pretending queue quality is known.
    if not l2_available:
        total = min(total, 72)
    grade = "A" if total >= 85 else ("B" if total >= 75 else ("C" if total >= 60 else "D"))
    confidence = "高" if l2_available and l2.event_count >= 100 else ("中" if l2_available else "低")
    if q.is_st or q.is_suspended:
        total = 0
        grade = "D"
        warnings.append("ST 或停牌证券不进入正常打板候选。")
    if not at_limit and not near_limit:
        warnings.append("尚未触及或接近涨停价；该评分不能解释为涨停封板质量。")
    return LimitUpQuality(symbol=q.symbol, name=q.name, total_score=round(total, 1),
                          grade=grade, confidence=confidence, components=comps,
                          warnings=warnings, l2_used=l2_available)
