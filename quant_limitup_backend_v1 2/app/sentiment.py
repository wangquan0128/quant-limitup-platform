from typing import List
from pydantic import BaseModel
from .models import Quote
from .strategies import evaluate_quote
from .models import StrategyConfig

class SentimentMetrics(BaseModel):
    sample_size: int
    limit_up_count: int
    near_limit_count: int
    down_count: int
    limit_up_ratio: float
    average_change_pct: float
    average_amount: float
    max_board_height: int
    phase: str
    phase_score: int
    confidence: str
    warnings: list[str]

def classify_market(quotes: List[Quote]) -> SentimentMetrics:
    """
    Prototype market-regime classifier. It only sees the supplied universe;
    a production implementation must calculate from a complete exchange universe,
    official limit states, historical breadth and rolling time-series.
    """
    if not quotes:
        return SentimentMetrics(sample_size=0, limit_up_count=0, near_limit_count=0,
            down_count=0, limit_up_ratio=0, average_change_pct=0, average_amount=0,
            max_board_height=0, phase="数据不足", phase_score=0, confidence="无",
            warnings=["没有行情样本。"])
    valid = [q for q in quotes if not q.is_suspended]
    limit_up = [q for q in valid if q.limit_up and q.last >= q.limit_up * 0.999]
    near = [q for q in valid if q.limit_up and q.last >= q.limit_up * 0.985]
    down = [q for q in valid if q.change_pct <= -7]
    max_board = max((q.board_count for q in valid), default=0)
    avg_pct = sum(q.change_pct for q in valid) / max(len(valid), 1)
    avg_amount = sum(q.amount for q in valid) / max(len(valid), 1)
    # This deliberately conservative score is a prototype, not a calibrated market index.
    score = 50 + len(limit_up) * 8 - len(down) * 10 + max_board * 3 + avg_pct * 2
    score = max(0, min(100, int(round(score))))
    if score < 20:
        phase = "冰点期"
    elif score < 35:
        phase = "退潮期"
    elif score < 48:
        phase = "分歧期"
    elif score < 60:
        phase = "修复期"
    elif score < 75:
        phase = "启动期"
    else:
        phase = "加速期"
    warnings = [
        "当前为演示行情样本，不能代表A股全市场情绪。",
        "正式版需补充全市场涨跌停统计、炸板历史、晋级率和至少数周滚动序列。",
        "情绪阶段仅用于研究和风险提示，不构成交易建议。"
    ]
    return SentimentMetrics(sample_size=len(valid), limit_up_count=len(limit_up),
        near_limit_count=len(near), down_count=len(down),
        limit_up_ratio=round(len(limit_up)/max(len(valid),1)*100,2),
        average_change_pct=round(avg_pct,2), average_amount=round(avg_amount,2),
        max_board_height=max_board, phase=phase, phase_score=score,
        confidence="低", warnings=warnings)

class LimitUpMonitorItem(BaseModel):
    symbol: str
    name: str
    change_pct: float
    amount: float
    turnover_rate: float | None
    board_count: int
    sector: str
    at_limit: bool
    near_limit: bool
    quality_score: float
    quality_grade: str
    confidence: str
    strategy_tags: list[str]
    warnings: list[str]
