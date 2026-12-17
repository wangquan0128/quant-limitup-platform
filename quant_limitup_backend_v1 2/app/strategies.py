from typing import List
from uuid import uuid4
from .models import Quote, Signal, StrategyName, StrategyConfig

def _signal(q: Quote, strategy: StrategyName, score: float, reasons: list[str]) -> Signal:
    return Signal(id=str(uuid4()), symbol=q.symbol, name=q.name, strategy=strategy,
                  score=round(min(score, 100), 1), reason=reasons,
                  data_quality="demo" if not q.l2_available else "provider")

def evaluate_quote(q: Quote, cfg: StrategyConfig) -> List[Signal]:
    """Transparent rule-based starter rules; thresholds are research defaults, not advice."""
    out = []
    if q.is_st or q.is_suspended or q.prev_close <= 0:
        return out
    pct = q.change_pct
    amount_ok = q.amount >= cfg.min_amount
    turnover_ok = (q.turnover_rate or 0) >= cfg.min_turnover
    at_limit = q.limit_up is not None and q.last >= q.limit_up * 0.999
    near_limit = q.limit_up is not None and q.last >= q.limit_up * 0.985

    if at_limit and q.board_count <= 1 and amount_ok and turnover_ok:
        out.append(_signal(q, StrategyName.FIRST_LIMIT, 65 + min((q.turnover_rate or 0), 8),
                           ["触及涨停价附近", "成交额达到基础阈值", "换手率达到基础阈值"]))
    if at_limit and q.board_count >= 2:
        out.append(_signal(q, StrategyName.SECOND_BOARD, 68 + min(q.board_count * 2, 15),
                           ["当前处于连板状态", "需进一步核验竞价承接与封单质量"]))
    if at_limit and q.board_count >= 2 and amount_ok:
        out.append(_signal(q, StrategyName.LEADER, 70,
                           ["连板高度满足初筛", "板块龙头身份尚需全市场横向比较"]))
    if near_limit and q.limit_up and q.last < q.limit_up and q.high and q.high >= q.limit_up * 0.999:
        out.append(_signal(q, StrategyName.RESEAL, 62,
                           ["盘中曾触及涨停价", "当前未封板；需要连续行情验证回封过程"]))
    if q.auction_change_pct is not None and q.auction_amount is not None:
        if 1.5 <= q.auction_change_pct <= 7.5 and q.auction_amount >= 5_000_000:
            out.append(_signal(q, StrategyName.AUCTION, 60,
                               ["竞价涨幅处于研究区间", "竞价成交额达到初筛阈值"]))
    if q.auction_change_pct is not None and pct >= 3 and q.auction_change_pct >= 1:
        out.append(_signal(q, StrategyName.WEAK_TO_STRONG, 60,
                           ["竞价与盘中涨幅均为正", "需结合前一交易日强弱及分时承接验证"]))
    return [s for s in out if s.score >= cfg.min_score]
