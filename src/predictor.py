"""
预测引擎
整合 Elo 排名、近期战绩、赔率隐含概率、主/中立场修正、
伤病修正和泊松分布来预测比赛结果。
"""
import math
import logging
from scipy.stats import poisson

from src.config import INITIAL_ELO, DEFAULT_ELO, K_FACTOR
from src import database as db

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────
# Elo 评分系统
# ─────────────────────────────────────────────────────────────

def get_elo(team: str) -> float:
    """
    获取球队 Elo 值。
    优先从数据库排名表读取（联网更新），否则用 config 初始值。
    """
    ranking = db.get_ranking(team)
    if ranking and ranking.get("elo"):
        return ranking["elo"]
    return INITIAL_ELO.get(team, DEFAULT_ELO)


def get_fifa_rank(team: str) -> int | None:
    """获取球队 FIFA 排名。"""
    ranking = db.get_ranking(team)
    if ranking:
        return ranking.get("rank")
    from src.config import FIFA_RANKINGS
    info = FIFA_RANKINGS.get(team)
    return info["rank"] if info else None


def elo_expected_score(elo_a: float, elo_b: float) -> float:
    """Elo 期望得分公式：E_A = 1 / (1 + 10^((R_B - R_A)/400))"""
    return 1.0 / (1.0 + 10 ** ((elo_b - elo_a) / 400.0))


def elo_win_prob(elo_home: float, elo_away: float, neutral: bool = True) -> tuple[float, float, float]:
    """
    基于 Elo 差值计算胜/平/负概率。
    neutral: 是否为中立场（世界杯大多为中立场）
    """
    home_advantage = 0.0 if neutral else 65.0  # 主场加约 65 Elo
    adj_home = elo_home + home_advantage
    p_home_win = elo_expected_score(adj_home, elo_away)

    # 将二元期望转化为三路概率（胜/平/负）
    # 经验公式：平局概率 ≈ 基础值 - |Elo差| * 系数
    elo_diff = abs(adj_home - elo_away)
    draw_base = 0.30  # 世界杯平均平局率约 25~30%
    draw_prob = max(0.10, draw_base - elo_diff * 0.0008)

    remaining = 1.0 - draw_prob
    win_prob  = remaining * p_home_win
    lose_prob = remaining * (1.0 - p_home_win)

    return win_prob, draw_prob, lose_prob


# ─────────────────────────────────────────────────────────────
# 近期战绩修正
# ─────────────────────────────────────────────────────────────

def form_factor(team: str) -> float:
    """
    根据近 5 场战绩计算状态因子。
    返回 -0.10 ~ +0.10 的修正值。
    """
    form = db.get_recent_form(team)
    if not form:
        return 0.0
    points = {"W": 3, "D": 1, "L": 0}
    total = sum(points.get(r, 0) for r in form)
    max_total = len(form) * 3
    ratio = total / max_total if max_total > 0 else 0.5
    # 0.5 → 0.0 修正，全赢 → +0.10，全输 → -0.10
    return (ratio - 0.5) * 0.20


# ─────────────────────────────────────────────────────────────
# 伤病修正
# ─────────────────────────────────────────────────────────────

def injury_factor(team: str) -> float:
    """
    根据伤病名单计算实力折损。
    返回 0 ~ -0.15 的修正值。
    """
    injuries = db.get_injuries(team)
    if not injuries:
        return 0.0
    total_impact = sum(inj.get("impact", 0.03) for inj in injuries)
    return -min(total_impact, 0.15)


# ─────────────────────────────────────────────────────────────
# 赔率隐含概率
# ─────────────────────────────────────────────────────────────

def odds_to_probs(home_odds: float, draw_odds: float, away_odds: float) -> tuple[float, float, float]:
    """将欧赔转化为归一化概率（去除抽水）。"""
    if home_odds <= 1 or draw_odds <= 1 or away_odds <= 1:
        return 0.4, 0.3, 0.3  # 异常赔率兜底
    raw_h = 1.0 / home_odds
    raw_d = 1.0 / draw_odds
    raw_a = 1.0 / away_odds
    margin = raw_h + raw_d + raw_a
    if margin <= 0:
        return 0.4, 0.3, 0.3
    return raw_h / margin, raw_d / margin, raw_a / margin


# ─────────────────────────────────────────────────────────────
# 泊松分布估计比分
# ─────────────────────────────────────────────────────────────

def poisson_score_probs(lambda_home: float, lambda_away: float,
                        max_goals: int = 7) -> dict[tuple[int,int], float]:
    """
    用双泊松分布计算各比分概率。
    返回 {(h, a): prob} 字典。
    """
    probs = {}
    for h in range(max_goals + 1):
        for a in range(max_goals + 1):
            p = poisson.pmf(h, lambda_home) * poisson.pmf(a, lambda_away)
            probs[(h, a)] = p
    return probs


def estimate_lambdas(win_prob: float, draw_prob: float, lose_prob: float,
                     avg_total_goals: float = 2.5) -> tuple[float, float]:
    """
    从胜平负概率反推泊松参数 λ_home, λ_away。
    使用简单迭代法逼近。
    """
    best_lh, best_la = 1.25, 1.25
    best_err = float("inf")

    for lh_10 in range(3, 35):
        for la_10 in range(3, 35):
            lh = lh_10 / 10.0
            la = la_10 / 10.0
            sp = poisson_score_probs(lh, la, max_goals=5)
            calc_win  = sum(p for (h, a), p in sp.items() if h > a)
            calc_draw = sum(p for (h, a), p in sp.items() if h == a)
            calc_lose = sum(p for (h, a), p in sp.items() if h < a)
            err = ((calc_win - win_prob)**2 +
                   (calc_draw - draw_prob)**2 +
                   (calc_lose - lose_prob)**2)
            if err < best_err:
                best_err = err
                best_lh, best_la = lh, la

    return best_lh, best_la


def most_likely_score(lambda_home: float, lambda_away: float,
                      top_n: int = 3) -> list[tuple[tuple[int,int], float]]:
    """返回概率最高的 N 个比分。"""
    probs = poisson_score_probs(lambda_home, lambda_away)
    sorted_probs = sorted(probs.items(), key=lambda x: -x[1])
    return sorted_probs[:top_n]


# ─────────────────────────────────────────────────────────────
# 爆冷指数
# ─────────────────────────────────────────────────────────────

def compute_upset_index(win_prob: float, draw_prob: float, lose_prob: float,
                        form_home: float, form_away: float) -> float:
    """
    计算爆冷指数 (0~1)。
    弱队赢面越大 + 弱队近期状态好 → 爆冷指数高。
    """
    # 弱队（客队视为可能爆冷方）赢面
    underdog_prob = lose_prob  # 从主队视角，lose = 客队赢

    # 状态差：客队状态好 + 主队状态差 → 爆冷更可能
    form_diff = max(0, form_away - form_home)

    # 综合指数
    raw = underdog_prob * 0.7 + form_diff * 1.5 + (draw_prob * 0.2)
    return round(min(max(raw, 0.0), 1.0), 3)


# ─────────────────────────────────────────────────────────────
# 综合分析
# ─────────────────────────────────────────────────────────────

def predict_match(match: dict) -> dict:
    """
    对单场比赛进行完整预测，返回结果字典。

    输入 match 字段：
        id, home_team, away_team, match_time, stage, venue

    输出字段：
        win_prob, draw_prob, lose_prob,
        predicted_home_score, predicted_away_score,
        upset_index, top_scores,
        lambda_home, lambda_away,
        elo_home, elo_away,
        form_home, form_away,
        injury_home, injury_away,
        analysis_zh
    """
    home = match["home_team"]
    away = match["away_team"]

    # 1. Elo 基础概率
    elo_h = get_elo(home)
    elo_a = get_elo(away)
    neutral = True  # 世界杯默认为中立场
    win_p, draw_p, lose_p = elo_win_prob(elo_h, elo_a, neutral=neutral)

    # 2. 近期战绩修正
    form_h = form_factor(home)
    form_a = form_factor(away)
    win_p  += form_h * 0.5
    lose_p += form_a * 0.5
    draw_p  = max(0.05, 1.0 - win_p - lose_p)

    # 3. 伤病修正
    inj_h = injury_factor(home)
    inj_a = injury_factor(away)
    win_p  += inj_h * 0.3 - inj_a * 0.3
    lose_p += inj_a * 0.3 - inj_h * 0.3
    draw_p  = max(0.05, 1.0 - win_p - lose_p)

    # 4. 赔率融合（如有）
    latest_odds = db.get_latest_odds(match.get("id", 0))
    odds_probs = None
    if latest_odds:
        oh = latest_odds["home_odds"]
        od = latest_odds["draw_odds"]
        oa = latest_odds["away_odds"]
        if oh and od and oa:
            odds_probs = odds_to_probs(oh, od, oa)
            # 加权融合：模型 60% + 赔率 40%
            w_model, w_odds = 0.6, 0.4
            win_p  = win_p * w_model + odds_probs[0] * w_odds
            draw_p = draw_p * w_model + odds_probs[1] * w_odds
            lose_p = lose_p * w_model + odds_probs[2] * w_odds

    # 归一化
    total = win_p + draw_p + lose_p
    if total > 0:
        win_p  /= total
        draw_p /= total
        lose_p /= total

    # 5. 泊松估计比分
    lh, la = estimate_lambdas(win_p, draw_p, lose_p)
    top_scores = most_likely_score(lh, la, top_n=3)
    pred_score = top_scores[0][0]  # 最可能比分

    # 6. 爆冷指数
    upset = compute_upset_index(win_p, draw_p, lose_p, form_h, form_a)

    # FIFA 排名
    rank_h = get_fifa_rank(home)
    rank_a = get_fifa_rank(away)

    # 7. 生成中文分析
    analysis = _generate_analysis(
        home, away, elo_h, elo_a, rank_h, rank_a,
        win_p, draw_p, lose_p,
        pred_score, top_scores, upset, form_h, form_a, inj_h, inj_a,
        latest_odds, odds_probs,
        match.get("stage", ""), match.get("competition", "")
    )

    return {
        "win_prob":             round(win_p, 4),
        "draw_prob":            round(draw_p, 4),
        "lose_prob":            round(lose_p, 4),
        "predicted_home_score": pred_score[0],
        "predicted_away_score": pred_score[1],
        "upset_index":          upset,
        "top_scores":           top_scores,
        "lambda_home":          round(lh, 2),
        "lambda_away":          round(la, 2),
        "elo_home":             round(elo_h, 1),
        "elo_away":             round(elo_a, 1),
        "rank_home":            rank_h,
        "rank_away":            rank_a,
        "form_home":            form_h,
        "form_away":            form_a,
        "injury_home":          inj_h,
        "injury_away":          inj_a,
        "analysis_zh":          analysis,
        "model_version":        "v2.0",
    }


def _generate_analysis(home: str, away: str,
                       elo_h: float, elo_a: float,
                       rank_h: int | None, rank_a: int | None,
                       win_p: float, draw_p: float, lose_p: float,
                       pred_score: tuple, top_scores: list,
                       upset: float,
                       form_h: float, form_a: float,
                       inj_h: float, inj_a: float,
                       latest_odds, odds_probs,
                       stage: str, competition: str) -> str:
    """生成中文赛前分析文本。"""
    elo_diff = elo_h - elo_a
    elo_desc = "势均力敌" if abs(elo_diff) < 50 else (
        f"{home}实力占优" if elo_diff > 0 else f"{away}实力占优"
    )

    win_pct  = f"{win_p*100:.1f}%"
    draw_pct = f"{draw_p*100:.1f}%"
    lose_pct = f"{lose_p*100:.1f}%"

    lines = []
    header = f"【{stage}】" if stage else ""
    if competition:
        header += f"（{competition}）"
    lines.append(f"{header}{home} vs {away}")
    lines.append("")

    # FIFA 排名
    if rank_h and rank_a:
        lines.append(
            f"FIFA 世界排名：{home}第 {rank_h} 名 | {away}第 {rank_a} 名"
            f"（差距 {abs(rank_h - rank_a)} 位）。"
        )

    # Elo 分析
    lines.append(f"Elo 评分：{home}（{elo_h:.0f}）vs {away}（{elo_a:.0f}），{elo_desc}。")

    # 概率总结
    if win_p > 0.5:
        verdict = f"{home}取胜概率较高（{win_pct}），是本场比赛的明确热门。"
    elif lose_p > 0.5:
        verdict = f"{away}取胜概率较高（{lose_pct}），客队在纸面实力上占据上风。"
    elif draw_p > 0.3:
        verdict = f"本场平局概率达到 {draw_pct}，双方势均力敌，有较大概率拖入僵局。"
    else:
        verdict = f"本场比赛三项概率接近（胜 {win_pct} / 平 {draw_pct} / 负 {lose_pct}），悬念十足。"
    lines.append(verdict)

    # Top 3 比分
    if top_scores:
        score_strs = [f"{s[0][0]}:{s[0][1]}（{s[1]*100:.1f}%）" for s in top_scores[:3]]
        lines.append(f"最可能比分 Top3：{'、'.join(score_strs)}。")

    # 状态分析
    if form_h > 0.05:
        lines.append(f"{home}近期状态出色，近5场表现上佳，士气正盛。")
    elif form_h < -0.05:
        lines.append(f"{home}近期状态低迷，近5场表现不佳，需要调整。")

    if form_a > 0.05:
        lines.append(f"{away}近期势头不错，连续拿到好成绩。")
    elif form_a < -0.05:
        lines.append(f"{away}近期状态堪忧，急需一场胜利来提振信心。")

    # 伤病
    if inj_h < -0.05:
        lines.append(f"{home}方面伤病问题较为严重，可能影响整体实力发挥。")
    if inj_a < -0.05:
        lines.append(f"{away}阵容也存在伤病隐患，关键球员的缺席将成为不确定因素。")

    # 赔率
    if latest_odds:
        lines.append(
            f"赔率方面，主胜 {latest_odds['home_odds']:.2f} / "
            f"平 {latest_odds['draw_odds']:.2f} / "
            f"客胜 {latest_odds['away_odds']:.2f}，"
            f"市场倾向与模型预测{'基本一致' if odds_probs else ''}。"
        )

    # 爆冷提示
    if upset > 0.5:
        lines.append(f"⚡ 爆冷指数 {upset:.2f}（较高），本场比赛存在较大冷门可能性，值得关注！")
    elif upset > 0.3:
        lines.append(f"爆冷指数 {upset:.2f}（中等），需警惕弱队反击。")

    return "\n".join(lines)


# ─────────────────────────────────────────────────────────────
# 批量预测
# ─────────────────────────────────────────────────────────────

def predict_all_matches(date_str: str | None = None) -> list[dict]:
    """对指定日期所有比赛进行预测并存储。"""
    matches = db.get_today_matches(date_str)
    results = []
    for m in matches:
        pred = predict_match(m)
        db.upsert_prediction(m["id"], pred)
        pred["match"] = m
        results.append(pred)
    return results
