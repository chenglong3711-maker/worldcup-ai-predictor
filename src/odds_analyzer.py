"""
赔率分析模块
分析赔率变化、庄家一致性、价值投注等。
"""
import logging
from src import database as db

logger = logging.getLogger(__name__)


def odds_movement_analysis(match_id: int) -> dict:
    """
    分析某场比赛的赔率变化趋势。
    返回：
      - latest: 最新赔率
      - first: 初始赔率
      - movement: 赔率变动方向及幅度
      - trend: 趋势描述
    """
    history = db.get_odds_for_match(match_id)
    if not history:
        return {"latest": None, "first": None, "movement": None, "trend": "无赔率数据"}

    latest = history[0]   # 按时间降序，第一条为最新
    first  = history[-1]  # 最后一条为最早

    movement = {
        "home":  round(latest["home_odds"] - first["home_odds"], 3),
        "draw":  round(latest["draw_odds"] - first["draw_odds"], 3),
        "away":  round(latest["away_odds"] - first["away_odds"], 3),
    }

    # 趋势判断
    trends = []
    if movement["home"] < -0.05:
        trends.append("主胜赔率下降，市场看好主队")
    elif movement["home"] > 0.05:
        trends.append("主胜赔率上升，市场对主队信心减弱")

    if movement["draw"] < -0.05:
        trends.append("平局赔率下降，平局可能性增大")
    elif movement["draw"] > 0.05:
        trends.append("平局赔率上升")

    if movement["away"] < -0.05:
        trends.append("客胜赔率下降，市场看好客队")
    elif movement["away"] > 0.05:
        trends.append("客胜赔率上升，客队信心减弱")

    if not trends:
        trends.append("赔率较为稳定，无明显变化")

    return {
        "latest":   latest,
        "first":    first,
        "movement": movement,
        "trend":    "；".join(trends),
        "history":  history,
    }


def find_value_bets(date_str: str | None = None) -> list[dict]:
    """
    寻找价值投注（模型概率 > 赔率隐含概率的比赛）。
    返回有价值投注的比赛列表。
    """
    predictions = db.get_predictions_for_date(date_str)
    value_bets = []

    for pred in predictions:
        if pred.get("win_prob") is None:
            continue
        odds = db.get_latest_odds(pred["id"])
        if not odds:
            continue

        from src.predictor import odds_to_probs
        oh = odds["home_odds"]
        od = odds["draw_odds"]
        oa = odds["away_odds"]
        if not all([oh, od, oa]):
            continue

        imp_h, imp_d, imp_a = odds_to_probs(oh, od, oa)

        # 价值 = 模型概率 - 隐含概率
        edges = {
            "home":  pred["win_prob"]  - imp_h,
            "draw":  pred["draw_prob"] - imp_d,
            "away":  pred["lose_prob"] - imp_a,
        }
        max_edge = max(edges.values())
        if max_edge > 0.05:  # 5% 以上算有价值
            best_side = max(edges, key=edges.get)
            side_zh = {"home": "主胜", "draw": "平局", "away": "客胜"}[best_side]
            value_bets.append({
                "match_id":   pred["id"],
                "home_team":  pred["home_team"],
                "away_team":  pred["away_team"],
                "match_time": pred["match_time"],
                "stage":      pred["stage"],
                "best_side":  best_side,
                "best_side_zh": side_zh,
                "edge":       round(max_edge, 4),
                "model_prob": round(edges[best_side] + (imp_h if best_side == "home" else
                                             imp_d if best_side == "draw" else imp_a), 4),
                "implied_prob": round(imp_h if best_side == "home" else
                                      imp_d if best_side == "draw" else imp_a, 4),
                "odds":       {"home": oh, "draw": od, "away": oa},
            })

    return sorted(value_bets, key=lambda x: -x["edge"])


def bookmaker_consensus(match_id: int) -> dict:
    """
    分析多个庄家赔率的一致性。
    返回平均赔率、标准差、一致性评级。
    """
    odds_list = db.get_odds_for_match(match_id)
    if not odds_list:
        return {"avg": None, "std": None, "consensus": "无数据"}

    homes = [o["home_odds"] for o in odds_list if o["home_odds"]]
    draws = [o["draw_odds"] for o in odds_list if o["draw_odds"]]
    aways = [o["away_odds"] for o in odds_list if o["away_odds"]]

    if not homes:
        return {"avg": None, "std": None, "consensus": "无数据"}

    import statistics
    avg = {
        "home":  round(statistics.mean(homes), 2),
        "draw":  round(statistics.mean(draws), 2),
        "away":  round(statistics.mean(aways), 2),
    }
    std = {
        "home":  round(statistics.stdev(homes), 3) if len(homes) > 1 else 0,
        "draw":  round(statistics.stdev(draws), 3) if len(draws) > 1 else 0,
        "away":  round(statistics.stdev(aways), 3) if len(aways) > 1 else 0,
    }
    avg_std = (std["home"] + std["draw"] + std["away"]) / 3
    if avg_std < 0.05:
        consensus = "高度一致"
    elif avg_std < 0.15:
        consensus = "基本一致"
    else:
        consensus = "分歧较大"

    return {"avg": avg, "std": std, "consensus": consensus, "count": len(homes)}
