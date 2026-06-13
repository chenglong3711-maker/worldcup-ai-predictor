"""
报告生成器
生成 Markdown 日报、CSV 预测表和社媒文案文件。
"""
import csv
import logging
from datetime import datetime
from pathlib import Path

from src.config import OUTPUT_DIR
from src import database as db
from src.predictor import predict_all_matches
from src.social_media import generate_social_post

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────
# 日报 Markdown
# ─────────────────────────────────────────────────────────────

def generate_daily_report(date_str: str | None = None) -> str:
    """生成每日预测报告 Markdown 文件。"""
    date_str = date_str or datetime.now().strftime("%Y-%m-%d")
    predictions = db.get_predictions_for_date(date_str)

    if not predictions:
        predict_all_matches(date_str)
        predictions = db.get_predictions_for_date(date_str)

    lines = []
    lines.append(f"# 世界杯 AI 预测日报 — {date_str}")
    lines.append("")
    lines.append("> **免责声明：本系统仅用于体育娱乐分析，不构成投注建议。**")
    lines.append("")
    lines.append(f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append("")

    # FIFA 排名 Top 10
    rankings = db.get_all_rankings()
    if rankings:
        lines.append("## FIFA 世界排名 Top 10")
        lines.append("")
        lines.append("| 排名 | 球队 | 积分 | Elo |")
        lines.append("|:---:|------|:---:|:---:|")
        for r in rankings[:10]:
            lines.append(f"| {r['rank']} | {r['team']} | {r['points']:.0f} | {r['elo']:.0f} |")
        lines.append("")
        lines.append("---")
        lines.append("")

    # 小组积分榜
    groups = db.get_all_groups("WC")
    if groups:
        lines.append("## 小组积分榜")
        lines.append("")
        for grp in groups:
            lines.append(f"### {grp} 组")
            lines.append("")
            lines.append("| 球队 | 场 | 胜 | 平 | 负 | 进 | 失 | 净胜 | 积分 |")
            lines.append("|------|:--:|:--:|:--:|:--:|:--:|:--:|:---:|:---:|")
            for row in db.get_standings("WC", grp):
                lines.append(
                    f"| {row['team']} | {row['played']} | {row['won']} | "
                    f"{row['drawn']} | {row['lost']} | {row['goals_for']} | "
                    f"{row['goals_against']} | {row['goal_diff']:+d} | {row['points']} |"
                )
            lines.append("")
        lines.append("---")
        lines.append("")

    lines.append("---")
    lines.append("")

    if not predictions:
        lines.append("今日暂无比赛安排。")
        _save_file("daily_report.md", "\n".join(lines))
        return "\n".join(lines)

    lines.append(f"## 今日比赛预测（共 {len(predictions)} 场）")
    lines.append("")

    for i, pred in enumerate(predictions, 1):
        home = pred.get("home_team", "?")
        away = pred.get("away_team", "?")
        stage = pred.get("stage", "")
        venue = pred.get("venue", "")
        time_ = pred.get("match_time", "")
        comp  = pred.get("competition", "")

        win_p  = pred.get("win_prob", 0) or 0
        draw_p = pred.get("draw_prob", 0) or 0
        lose_p = pred.get("lose_prob", 0) or 0
        pred_hs = pred.get("predicted_home_score", 0) or 0
        pred_as = pred.get("predicted_away_score", 0) or 0
        upset  = pred.get("upset_index", 0) or 0

        # FIFA 排名
        from src.predictor import get_fifa_rank
        rank_h = get_fifa_rank(home)
        rank_a = get_fifa_rank(away)
        rank_str = ""
        if rank_h and rank_a:
            rank_str = f"（FIFA排名: 第{rank_h} vs 第{rank_a}）"

        lines.append(f"## {i}. {home} vs {away} {rank_str}")
        lines.append("")
        if stage:
            lines.append(f"**赛事阶段：** {stage}  ")
        if venue:
            lines.append(f"**场地：** {venue}  ")
        if time_:
            lines.append(f"**开赛时间：** {time_}  ")
        lines.append("")

        lines.append("### 胜平负概率")
        lines.append("")
        lines.append(f"| 主胜 | 平局 | 客胜 |")
        lines.append(f"|:---:|:---:|:---:|")
        lines.append(f"| {win_p*100:.1f}% | {draw_p*100:.1f}% | {lose_p*100:.1f}% |")
        lines.append("")

        lines.append(f"**预测比分：** {pred_hs} : {pred_as}")
        lines.append("")

        upset_bar = "🟢" if upset < 0.3 else ("🟡" if upset < 0.5 else "🔴")
        lines.append(f"**爆冷指数：** {upset:.2f} {upset_bar}")
        lines.append("")

        # AI 分析
        analysis = pred.get("analysis_zh", "")
        if analysis:
            lines.append("### AI 赛前分析")
            lines.append("")
            lines.append(analysis)
            lines.append("")

        lines.append("---")
        lines.append("")

    report_text = "\n".join(lines)
    _save_file("daily_report.md", report_text)
    return report_text


# ─────────────────────────────────────────────────────────────
# CSV 预测表
# ─────────────────────────────────────────────────────────────

def generate_predictions_csv(date_str: str | None = None) -> str:
    """生成预测结果 CSV 文件。"""
    date_str = date_str or datetime.now().strftime("%Y-%m-%d")
    predictions = db.get_predictions_for_date(date_str)

    csv_path = OUTPUT_DIR / "predictions.csv"
    headers = [
        "date", "home_team", "away_team", "competition", "stage", "venue",
        "home_fifa_rank", "away_fifa_rank",
        "win_prob", "draw_prob", "lose_prob",
        "predicted_home_score", "predicted_away_score",
        "upset_index", "model_version"
    ]

    from src.predictor import get_fifa_rank
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        for pred in predictions:
            home = pred.get("home_team", "")
            away = pred.get("away_team", "")
            writer.writerow([
                date_str,
                home,
                away,
                pred.get("competition", ""),
                pred.get("stage", ""),
                pred.get("venue", ""),
                get_fifa_rank(home) or "",
                get_fifa_rank(away) or "",
                f"{pred.get('win_prob', 0) or 0:.4f}",
                f"{pred.get('draw_prob', 0) or 0:.4f}",
                f"{pred.get('lose_prob', 0) or 0:.4f}",
                pred.get("predicted_home_score", 0) or 0,
                pred.get("predicted_away_score", 0) or 0,
                f"{pred.get('upset_index', 0) or 0:.3f}",
                pred.get("model_version", "v2"),
            ])

    logger.info(f"CSV 预测表已保存: {csv_path}")
    return str(csv_path)


# ─────────────────────────────────────────────────────────────
# 社媒文案汇总
# ─────────────────────────────────────────────────────────────

def generate_social_posts(date_str: str | None = None) -> str:
    """为每场比赛生成社媒文案并汇总到文件。"""
    date_str = date_str or datetime.now().strftime("%Y-%m-%d")
    predictions = db.get_predictions_for_date(date_str)

    lines = []
    lines.append(f"# 世界杯社媒文案 — {date_str}")
    lines.append("")
    lines.append("> **免责声明：本系统仅用于体育娱乐分析，不构成投注建议。**")
    lines.append("")

    for pred in predictions:
        home = pred.get("home_team", "?")
        away = pred.get("away_team", "?")

        # 生成文案
        post = generate_social_post(pred)
        # 同时更新到数据库
        if pred.get("id"):
            db.upsert_prediction(pred["id"], {
                **{k: pred[k] for k in ["win_prob", "draw_prob", "lose_prob",
                                         "predicted_home_score", "predicted_away_score",
                                         "upset_index", "analysis_zh"] if k in pred},
                "social_post": post,
                "model_version": pred.get("model_version", "v1"),
            })

        lines.append(f"## {home} vs {away}")
        lines.append("")
        lines.append("### 抖音/小红书文案")
        lines.append("")
        lines.append(post)
        lines.append("")
        lines.append("---")
        lines.append("")

    text = "\n".join(lines)
    _save_file("social_posts.md", text)
    return text


# ─────────────────────────────────────────────────────────────
# 辅助
# ─────────────────────────────────────────────────────────────

def _save_file(filename: str, content: str):
    """保存文件到输出目录。"""
    path = OUTPUT_DIR / filename
    path.write_text(content, encoding="utf-8")
    logger.info(f"文件已保存: {path}")


def run_full_generation(date_str: str | None = None) -> dict:
    """运行完整生成流程：预测 + 日报 + CSV + 文案。"""
    date_str = date_str or datetime.now().strftime("%Y-%m-%d")

    # 预测
    predict_all_matches(date_str)

    # 生成文件
    report   = generate_daily_report(date_str)
    csv_path = generate_predictions_csv(date_str)
    social   = generate_social_posts(date_str)

    return {
        "report":   report,
        "csv_path": csv_path,
        "social":   social,
    }
