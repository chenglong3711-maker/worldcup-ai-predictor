"""
虚拟投注模块
处理虚拟货币下注、结算、盈亏计算。
仅用于体育娱乐模拟，不涉及真实资金。
"""
import logging
from datetime import datetime

from src import database as db

logger = logging.getLogger(__name__)

BET_TYPE_LABELS = {
    "home":  "主胜",
    "draw":  "平局",
    "away":  "客胜",
    "score": "比分",
}


def can_bet(stake: float) -> tuple[bool, str]:
    """检查是否可以下注。"""
    wallet = db.get_wallet()
    if stake <= 0:
        return False, "投注金额必须大于 0"
    if stake > wallet["balance"]:
        return False, f"余额不足（当前 {wallet['balance']:.0f} 币）"
    if stake > 5000:
        return False, "单笔投注上限 5000 币"
    return True, "OK"


def place_virtual_bet(match_id: int, bet_type: str, stake: float,
                      note: str = "") -> dict:
    """
    下注。
    match_id: 比赛 ID
    bet_type: "home" / "draw" / "away"
    stake:    投注金额
    返回 {"success": bool, "message": str, "bet_id": int|None}
    """
    ok, msg = can_bet(stake)
    if not ok:
        return {"success": False, "message": msg, "bet_id": None}

    if bet_type not in BET_TYPE_LABELS:
        return {"success": False, "message": "无效投注类型", "bet_id": None}

    # 获取当前赔率
    odds_data = db.get_latest_odds(match_id)
    if not odds_data:
        # 没有赔率数据时使用模型概率反推赔率
        preds = db.get_predictions_for_date()
        odds_map = {"home": 2.0, "draw": 3.2, "away": 3.5, "score": 8.0}
        for p in preds:
            if p["id"] == match_id and p.get("win_prob"):
                odds_map = {
                    "home":  round(1 / p["win_prob"], 2) if p["win_prob"] > 0.01 else 50,
                    "draw":  round(1 / p["draw_prob"], 2) if p["draw_prob"] > 0.01 else 50,
                    "away":  round(1 / p["lose_prob"], 2) if p["lose_prob"] > 0.01 else 50,
                    "score": 8.0,
                }
                break
        current_odds = odds_map.get(bet_type, 2.0)
    else:
        odds_key = {"home": "home_odds", "draw": "draw_odds", "away": "away_odds", "score": None}
        if bet_type == "score":
            current_odds = 8.0  # 比分默认赔率，后续由 place_score_bet 覆盖
        else:
            current_odds = odds_data[odds_key[bet_type]]

    if not current_odds or current_odds <= 1:
        return {"success": False, "message": "赔率异常", "bet_id": None}

    # 扣款
    db.update_wallet_balance(-stake)
    db.update_wallet_stats(bet_amount=stake)

    # 写入投注记录
    bet_id = db.place_bet(match_id, bet_type, stake, current_odds, note)

    label = BET_TYPE_LABELS[bet_type]
    wallet = db.get_wallet()
    logger.info(f"投注成功: bet_id={bet_id}, {label} {stake}币 @ {current_odds}")

    return {
        "success": True,
        "message": f"投注成功！{label} {stake:.0f} 币 @ 赔率 {current_odds:.2f}，"
                   f"若中奖可获 {stake * current_odds:.0f} 币。剩余余额 {wallet['balance']:.0f} 币。",
        "bet_id": bet_id,
        "odds": current_odds,
        "potential_payout": round(stake * current_odds, 2),
    }


def _get_score_odds(match_id: int) -> dict[tuple[int,int], float]:
    """
    获取各比分赔率。
    从预测的泊松参数计算概率，再转为赔率（含 15% 抽水）。
    返回 {(h, a): odds} 字典。
    """
    from src.predictor import poisson_score_probs

    # 获取泊松参数
    preds = db.get_predictions_for_date()
    lh, la = 1.3, 1.1  # 默认
    for p in preds:
        if p["id"] == match_id:
            lh = p.get("lambda_home", 1.3) or 1.3
            la = p.get("lambda_away", 1.1) or 1.1
            break

    probs = poisson_score_probs(lh, la, max_goals=5)
    margin = 1.15  # 15% 抽水
    odds_map = {}
    for (h, a), prob in probs.items():
        if prob > 0.001:
            odds_map[(h, a)] = round(margin / prob, 2)
    return odds_map


def get_score_odds_table(match_id: int) -> list[dict]:
    """
    获取比分赔率表（按赔率升序，前 15 个热门比分）。
    返回 [{"score": "1:0", "odds": 6.5, "prob": 0.153}, ...]
    """
    from src.predictor import poisson_score_probs

    preds = db.get_predictions_for_date()
    lh, la = 1.3, 1.1
    for p in preds:
        if p["id"] == match_id:
            lh = p.get("lambda_home", 1.3) or 1.3
            la = p.get("lambda_away", 1.1) or 1.1
            break

    probs = poisson_score_probs(lh, la, max_goals=5)
    margin = 1.15
    table = []
    for (h, a), prob in sorted(probs.items(), key=lambda x: -x[1]):
        if prob < 0.005:
            continue
        table.append({
            "score": f"{h}:{a}",
            "home_g": h,
            "away_g": a,
            "odds":  round(margin / prob, 2),
            "prob":  round(prob * 100, 1),
        })
        if len(table) >= 20:
            break
    return table


def place_score_bet(match_id: int, score: str, stake: float,
                    note: str = "") -> dict:
    """
    比分投注。
    score: "2:1" 格式
    返回 {"success": bool, "message": str, ...}
    """
    ok, msg = can_bet(stake)
    if not ok:
        return {"success": False, "message": msg, "bet_id": None}

    # 解析比分
    try:
        parts = score.split(":")
        h, a = int(parts[0]), int(parts[1])
    except (ValueError, IndexError):
        return {"success": False, "message": "比分格式错误，如 2:1", "bet_id": None}

    if h < 0 or a < 0 or h > 10 or a > 10:
        return {"success": False, "message": "比分不合理", "bet_id": None}

    # 计算该比分赔率
    odds_table = get_score_odds_table(match_id)
    target_odds = None
    for row in odds_table:
        if row["home_g"] == h and row["away_g"] == a:
            target_odds = row["odds"]
            break

    if target_odds is None:
        # 低概率比分使用固定高赔率
        target_odds = 50.0

    # 扣款
    db.update_wallet_balance(-stake)
    db.update_wallet_stats(bet_amount=stake)

    # 写入投注记录（note 保存比分）
    bet_note = f"{score}|{note}" if note else score
    bet_id = db.place_bet(match_id, "score", stake, target_odds, bet_note)

    wallet = db.get_wallet()
    logger.info(f"比分投注成功: bet_id={bet_id}, {score} {stake}币 @ {target_odds}")

    return {
        "success": True,
        "message": (
            f"比分投注成功！预测 {score}，投入 {stake:.0f} 币 @ 赔率 {target_odds:.1f}，"
            f"若命中可获 {stake * target_odds:,.0f} 币！"
            f"剩余余额 {wallet['balance']:,.0f} 币。"
        ),
        "bet_id": bet_id,
        "odds": target_odds,
        "score": score,
        "potential_payout": round(stake * target_odds, 2),
    }


def settle_all_pending() -> list[dict]:
    """
    结算所有待处理的投注。
    根据比赛实际结果（home_score / away_score）判断胜负。
    返回结算详情列表。
    """
    pending = db.get_pending_bets()
    results = []

    for bet in pending:
        if bet["match_status"] != "finished":
            continue  # 比赛还没结束
        if bet["home_score"] is None or bet["away_score"] is None:
            continue  # 比分未知

        hs = bet["home_score"]
        as_ = bet["away_score"]

        # 判断实际结果
        if hs > as_:
            actual = "home"
        elif hs == as_:
            actual = "draw"
        else:
            actual = "away"

        # 比分投注：精确匹配
        if bet["bet_type"] == "score":
            predicted_score = bet.get("note", "").split("|")[0]  # "2:1" 格式
            actual_score = f"{hs}:{as_}"
            won = predicted_score == actual_score
            label = f"比分 {predicted_score}"
            actual_label = f"实际 {actual_score}"
        else:
            won = bet["bet_type"] == actual
            label = BET_TYPE_LABELS.get(bet["bet_type"], bet["bet_type"])
            actual_label = BET_TYPE_LABELS.get(actual, actual)

        payout = bet["stake"] * bet["odds"] if won else 0.0

        # 结算
        db.settle_bet(bet["id"], won, payout)

        if won:
            db.update_wallet_balance(payout)
            db.update_wallet_stats(won=payout)
        else:
            db.update_wallet_stats(lost=bet["stake"])

        profit = payout - bet["stake"] if won else -bet["stake"]

        results.append({
            "bet_id":     bet["id"],
            "match":      f"{bet['home_team']} {hs}:{as_} {bet['away_team']}",
            "bet_type":   label,
            "actual":     actual_label,
            "stake":      bet["stake"],
            "odds":       bet["odds"],
            "won":        won,
            "payout":     payout,
            "profit":     profit,
        })

    if results:
        logger.info(f"结算完成: {len(results)} 笔投注")
    return results


def get_portfolio_summary() -> dict:
    """获取账户综合概览。"""
    wallet = db.get_wallet()
    stats  = db.get_bet_stats()
    return {
        "balance":      wallet["balance"],
        "initial":      db.INITIAL_BALANCE,
        "total_staked": stats["total_staked"],
        "total_bets":   stats["total_bets"],
        "won":          stats["won_count"],
        "lost":         stats["lost_count"],
        "pending":      stats["pending"],
        "win_rate":     stats["win_rate"],
        "net_profit":   stats["net_profit"],
        "roi":          round(stats["net_profit"] / stats["total_staked"] * 100, 1)
                        if stats["total_staked"] > 0 else 0,
        "pnl":          round(wallet["balance"] - db.INITIAL_BALANCE, 2),
    }
