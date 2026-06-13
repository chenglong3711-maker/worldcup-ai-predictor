"""
社媒文案生成器
生成抖音、小红书风格的赛前宣传文案。
"""
import random


# ─────────────────────────────────────────────────────────────
# 文案模板
# ─────────────────────────────────────────────────────────────

_DOUYIN_TEMPLATES = [
    "世界杯{stage}焦点战！{home} vs {away}，AI预测比分 {score_h}:{score_a}，{verdict}！#世界杯 #足球 #AI预测",
    "今日世界杯看点：{home}对决{away}！模型给出{win_pct}%胜率，{hot_take}  #世界杯预测 #足球分析",
    "{home}和{away}谁能笑到最后？AI说：{score_h}:{score_a}！{upset_note} #世界杯 #足球预测 #AI",
    "世界杯日报来了！{home} vs {away}，{elo_desc}，预测{verdict}！你同意吗？#世界杯AI预测",
]

_XIAOHONGSHU_TEMPLATES = [
    "🏆 世界杯AI日报 | {home} vs {away}\n\n"
    "📊 胜平负概率：{win_pct}% / {draw_pct}% / {lose_pct}%\n"
    "⚽ 预测比分：{score_h}:{score_a}\n"
    "🔥 爆冷指数：{upset_bar} {upset_val}\n\n"
    "{analysis_short}\n\n"
    "#世界杯 #足球预测 #AI分析 #世界杯2026",

    "⚽ 今日世界杯赛事预测\n\n"
    "🆚 {home} vs {away}\n"
    "⏰ {match_time}\n"
    "📍 {stage}\n\n"
    "🤖 AI预测结果：\n"
    "· 主胜 {win_pct}% | 平 {draw_pct}% | 客胜 {lose_pct}%\n"
    "· 最可能比分 {score_h}:{score_a}\n"
    "· 爆冷指数 {upset_val}\n\n"
    "{analysis_short}\n\n"
    "#世界杯 #足球 #AI预测 #赛事分析",
]

_VERDICT_TEMPLATES = {
    "home_win":  [
        "{home}大概率拿下",
        "{home}主场气势如虹",
        "看好{home}全取三分",
    ],
    "away_win":  [
        "{away}实力更胜一筹",
        "客队{away}有望取胜",
        "{away}状态火热难挡",
    ],
    "draw":      [
        "双方势均力敌可能平局收场",
        "平局概率很高",
        "这场可能握手言和",
    ],
    "uncertain": [
        "悬念十足难以预测",
        "这场比赛充满变数",
        "谁都可能赢",
    ],
}


def generate_social_post(prediction: dict) -> str:
    """
    根据预测结果生成综合社媒文案（适用于抖音 + 小红书）。

    prediction 字段：
        win_prob, draw_prob, lose_prob,
        predicted_home_score, predicted_away_score,
        upset_index, analysis_zh,
        home_team, away_team, stage, match_time 等
    """
    home = prediction.get("home_team", "主队")
    away = prediction.get("away_team", "客队")
    stage = prediction.get("stage", "") or "小组赛"

    win_p  = prediction.get("win_prob", 0.33)
    draw_p = prediction.get("draw_prob", 0.33)
    lose_p = prediction.get("lose_prob", 0.33)
    score_h = prediction.get("predicted_home_score", 1)
    score_a = prediction.get("predicted_away_score", 1)
    upset  = prediction.get("upset_index", 0.0)

    win_pct  = f"{win_p*100:.0f}"
    draw_pct = f"{draw_p*100:.0f}"
    lose_pct = f"{lose_p*100:.0f}"

    # 判断结果类型
    if win_p > 0.5:
        verdict_type = "home_win"
    elif lose_p > 0.5:
        verdict_type = "away_win"
    elif draw_p > 0.3:
        verdict_type = "draw"
    else:
        verdict_type = "uncertain"

    verdict = random.choice(_VERDICT_TEMPLATES[verdict_type]).format(
        home=home, away=away
    )

    # 爆冷提示
    if upset > 0.5:
        upset_note = "⚡ 冷门预警！这场比赛可能出大冷门！"
        upset_bar  = "🔴 高"
    elif upset > 0.3:
        upset_note = "🟡 需警惕冷门"
        upset_bar  = "🟡 中"
    else:
        upset_note = "🟢 结果较明确"
        upset_bar  = "🟢 低"

    upset_val = f"{upset:.2f}"

    # Elo 描述
    elo_h = prediction.get("elo_home", 1500)
    elo_a = prediction.get("elo_away", 1500)
    if abs(elo_h - elo_a) < 50:
        elo_desc = "双方实力旗鼓相当"
    elif elo_h > elo_a:
        elo_desc = f"{home}纸面实力占优"
    else:
        elo_desc = f"{away}纸面实力更强"

    # 简短分析（取分析文本前两句）
    analysis_full = prediction.get("analysis_zh", "")
    analysis_lines = [l for l in analysis_full.split("\n") if l.strip()]
    analysis_short = "\n".join(analysis_lines[:2]) if analysis_lines else f"AI看好{verdict}"

    match_time = prediction.get("match_time", "")

    # 随机选模板
    template = random.choice(_XIAOHONGSHU_TEMPLATES)
    post = template.format(
        home=home, away=away, stage=stage,
        win_pct=win_pct, draw_pct=draw_pct, lose_pct=lose_pct,
        score_h=score_h, score_a=score_a,
        upset_bar=upset_bar, upset_val=upset_val,
        verdict=verdict, hot_take=verdict,
        upset_note=upset_note, elo_desc=elo_desc,
        analysis_short=analysis_short,
        match_time=match_time,
    )

    # 追加抖音标签行
    douyin_tags = f"\n\n---\n🎬 抖音文案：{home}vs{away}，AI预测{score_h}:{score_a}，{verdict}！#世界杯 #AI预测 #足球"

    return post + douyin_tags
