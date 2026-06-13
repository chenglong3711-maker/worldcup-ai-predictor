"""
世界杯 AI 娱乐预测日报系统 — Streamlit 主界面 v2

启动命令：
    streamlit run app.py

免责声明：本系统仅用于体育娱乐分析，不构成投注建议。
"""
import sys
import logging
from pathlib import Path
from datetime import datetime, timedelta

import streamlit as st
import pandas as pd
import plotly.graph_objects as go

# ── 将项目根目录加入 sys.path ──────────────────────────────
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import USE_MOCK, OUTPUT_DIR, FIFA_RANKINGS
from src import database as db
from src.data_fetcher import run_full_update, fetch_and_store_rankings
from src.predictor import predict_all_matches, predict_match, get_fifa_rank
from src.odds_analyzer import odds_movement_analysis, find_value_bets, bookmaker_consensus
from src.report_generator import run_full_generation
from src.scheduler import (
    start_scheduler, stop_scheduler, get_scheduler_status,
    trigger_manual_update,
)
from src.social_media import generate_social_post
from src.virtual_bet import (
    place_virtual_bet, place_score_bet, settle_all_pending,
    get_portfolio_summary, get_score_odds_table,
    can_bet, BET_TYPE_LABELS,
)

# ── 日志 ──
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("app")

# ── 页面配置 ──
st.set_page_config(page_title="世界杯 AI 预测日报", page_icon="⚽", layout="wide")

# ── 初始化 ──
db.init_db()
fetch_and_store_rankings()  # 确保排名数据存在


# ─────────────────────────────────────────────────────────────
# 侧边栏
# ─────────────────────────────────────────────────────────────

def render_sidebar():
    st.sidebar.title("⚽ 世界杯 AI 预测日报")

    # 钱包面板
    wallet = db.get_wallet()
    bal = wallet["balance"]
    bal_color = "green" if bal >= db.INITIAL_BALANCE else "red"
    st.sidebar.markdown(f"#### 💰 虚拟钱包")
    c1, c2 = st.sidebar.columns(2)
    with c1:
        st.sidebar.metric("余额", f"{bal:,.0f} 币")
    with c2:
        pnl = bal - db.INITIAL_BALANCE
        st.sidebar.metric("盈亏", f"{pnl:+,.0f}", delta=f"{pnl:+.0f}")
    st.sidebar.markdown("---")
    st.sidebar.markdown("---")

    # 数据源状态
    if USE_MOCK:
        st.sidebar.info("🌐 免费联网模式 + Mock 兜底\n\n已自动尝试在线数据源，无法联网时回退到演示数据。")
    else:
        st.sidebar.success("🔗 已连接 API 数据源")

    st.sidebar.markdown("---")

    # 日期选择 — 默认明天
    tomorrow = (datetime.now() + timedelta(days=1)).date()
    selected_date = st.sidebar.date_input(
        "📅 选择预测日期",
        value=tomorrow,
        key="date_picker",
        help="默认选择明天，可手动切换任意日期",
    )

    st.sidebar.markdown("---")

    # 一键联网更新 + 预测
    if st.sidebar.button("🌐 联网更新 + 预测", use_container_width=True):
        date_s = str(selected_date)
        with st.spinner(f"正在联网获取 {date_s} 数据并生成预测..."):
            trigger_manual_update(date_s)
        st.sidebar.success("更新完成！")
        st.rerun()

    col1, col2 = st.sidebar.columns(2)
    with col1:
        if st.button("🔄 拉取赛程", use_container_width=True):
            with st.spinner("联网拉取赛程..."):
                run_full_update(str(selected_date))
            st.rerun()
    with col2:
        if st.button("🤖 生成预测", use_container_width=True):
            with st.spinner("AI 预测中..."):
                predict_all_matches(str(selected_date))
            st.rerun()

    st.sidebar.markdown("")

    if st.sidebar.button("📄 生成全部报告", use_container_width=True):
        with st.spinner("正在生成日报/CSV/社媒文案..."):
            run_full_generation(str(selected_date))
        st.sidebar.success("报告已生成！查看 outputs/")
        st.rerun()

    st.sidebar.markdown("---")

    # 结算按钮
    if st.sidebar.button("🏁 结算已完赛投注", use_container_width=True):
        with st.spinner("正在结算..."):
            results = settle_all_pending()
        if results:
            won_count = sum(1 for r in results if r["won"])
            st.sidebar.success(f"结算完成！{len(results)} 笔，赢 {won_count} 笔")
        else:
            st.sidebar.info("暂无可结算的投注")
        st.rerun()

    # 重置钱包
    if st.sidebar.button("🔄 重置钱包（10000 币）"):
        db.reset_wallet()
        st.sidebar.success("钱包已重置")
        st.rerun()

    st.sidebar.markdown("---")

    # 定时任务
    sched_status = get_scheduler_status()
    if sched_status["running"]:
        st.sidebar.success(f"⏰ 定时任务运行中\n\n下次执行：{sched_status['next_run']}")
    else:
        st.sidebar.warning("⏰ 定时任务未启动")
        if st.sidebar.button("▶ 启动每日自动更新"):
            start_scheduler()
            st.rerun()

    st.sidebar.markdown("---")
    st.sidebar.caption("⚠️ 免责声明：本系统仅用于体育娱乐分析，不构成投注建议。")

    return str(selected_date)


# ─────────────────────────────────────────────────────────────
# 页面：比赛预测
# ─────────────────────────────────────────────────────────────

def page_predictions(selected_date: str):
    st.header(f"⚽ 比赛预测 — {selected_date}")

    predictions = db.get_predictions_for_date(selected_date)

    if not predictions:
        st.warning(f"日期 {selected_date} 暂无比赛数据。")
        if st.button("🌐 立即联网获取该日数据"):
            with st.spinner("正在联网获取数据..."):
                trigger_manual_update(selected_date)
            st.rerun()
        if USE_MOCK:
            if st.button("📦 加载演示数据"):
                with st.spinner("加载 Mock 数据..."):
                    run_full_update(selected_date)
                    predict_all_matches(selected_date)
                st.rerun()
        return

    # 概览
    total = len(predictions)
    with_pred = sum(1 for p in predictions if p.get("win_prob") is not None)
    avg_upset = sum(p.get("upset_index", 0) or 0 for p in predictions) / max(with_pred, 1)

    c1, c2, c3 = st.columns(3)
    with c1: st.metric("比赛场次", f"{total} 场")
    with c2: st.metric("已预测", f"{with_pred} 场")
    with c3: st.metric("平均爆冷指数", f"{avg_upset:.2f}")
    st.markdown("---")

    for pred in predictions:
        _render_match_card(pred)


def _render_match_card(pred: dict):
    home = pred.get("home_team", "?")
    away = pred.get("away_team", "?")
    stage = pred.get("stage", "")
    venue = pred.get("venue", "")
    comp  = pred.get("competition", "")
    match_time = pred.get("match_time", "")
    match_id = pred.get("id", 0)

    win_p  = pred.get("win_prob", 0) or 0
    draw_p = pred.get("draw_prob", 0) or 0
    lose_p = pred.get("lose_prob", 0) or 0
    pred_hs = pred.get("predicted_home_score", 0) or 0
    pred_as = pred.get("predicted_away_score", 0) or 0
    upset  = pred.get("upset_index", 0) or 0

    if win_p == 0 and draw_p == 0 and lose_p == 0:
        with st.container():
            st.markdown(f"#### {home} vs {away}")
            sub = " | ".join(filter(None, [comp, stage, venue, match_time]))
            st.caption(sub)
            st.info("尚未生成预测，请点击侧边栏「生成预测」")
            st.markdown("---")
        return

    # FIFA 排名
    rank_h = get_fifa_rank(home)
    rank_a = get_fifa_rank(away)
    rank_label = ""
    if rank_h and rank_a:
        rank_label = f"FIFA #{rank_h} vs #{rank_a}"

    with st.container():
        h1, h2 = st.columns([3, 1])
        with h1:
            st.markdown(f"### {home} vs {away}")
            sub_parts = [p for p in [comp, stage, venue, match_time, rank_label] if p]
            st.caption(" | ".join(sub_parts))
        with h2:
            upset_label = "低" if upset < 0.3 else ("中" if upset < 0.5 else "高")
            st.metric("爆冷指数", f"{upset:.2f}", delta=upset_label,
                       delta_color="normal" if upset < 0.3 else "inverse")

        # 概率指标
        c1, c2, c3, c4 = st.columns(4)
        with c1: st.metric(f"🏠 {home} 胜", f"{win_p*100:.1f}%")
        with c2: st.metric("🤝 平局", f"{draw_p*100:.1f}%")
        with c3: st.metric(f"✈️ {away} 胜", f"{lose_p*100:.1f}%")
        with c4: st.metric("⚽ 预测比分", f"{pred_hs} : {pred_as}")

        # 概率柱状图
        fig = go.Figure()
        fig.add_trace(go.Bar(
            x=[home, "平局", away],
            y=[win_p * 100, draw_p * 100, lose_p * 100],
            marker_color=["#2196F3", "#FF9800", "#F44336"],
            text=[f"{win_p*100:.1f}%", f"{draw_p*100:.1f}%", f"{lose_p*100:.1f}%"],
            textposition="auto",
        ))
        fig.update_layout(
            title="胜平负概率分布",
            yaxis_title="概率 (%)", yaxis_range=[0, 100],
            height=260, margin=dict(l=20, r=20, t=40, b=20),
        )
        st.plotly_chart(fig, use_container_width=True)

        with st.expander("📊 详细分析"):
            tab1, tab2, tab3 = st.tabs(["AI 赛前分析", "赔率数据", "社媒文案"])
            with tab1:
                analysis = pred.get("analysis_zh", "")
                st.markdown(analysis if analysis else "暂无分析")
            with tab2:
                _render_odds_tab(match_id)
            with tab3:
                social = pred.get("social_post", "") or generate_social_post(pred)
                st.markdown(social)
                st.download_button("📋 下载文案", social,
                                   file_name=f"social_{home}_vs_{away}.txt")

        st.markdown("---")


def _render_odds_tab(match_id: int):
    odds_data = odds_movement_analysis(match_id)
    latest = odds_data.get("latest")
    if not latest:
        st.info("暂无赔率数据")
        return
    c1, c2, c3 = st.columns(3)
    with c1: st.metric("主胜赔率", f"{latest['home_odds']:.2f}")
    with c2: st.metric("平局赔率", f"{latest['draw_odds']:.2f}")
    with c3: st.metric("客胜赔率", f"{latest['away_odds']:.2f}")
    movement = odds_data.get("movement")
    if movement:
        st.caption(
            f"变动: 主 {movement['home']:+.3f} | "
            f"平 {movement['draw']:+.3f} | "
            f"客 {movement['away']:+.3f}"
        )
    st.caption(f"趋势: {odds_data.get('trend', '')}")


# ─────────────────────────────────────────────────────────────
# 页面：FIFA 排名
# ─────────────────────────────────────────────────────────────

def page_rankings():
    st.header("🏆 FIFA 世界排名")
    st.caption("数据来源：FIFA 官方排名（2025年4月）")

    rankings = db.get_all_rankings()
    if not rankings:
        fetch_and_store_rankings()
        rankings = db.get_all_rankings()

    if not rankings:
        st.warning("排名数据加载失败")
        return

    df = pd.DataFrame(rankings)
    df = df.rename(columns={
        "rank": "排名", "team": "球队", "points": "FIFA积分", "elo": "Elo评分"
    })

    search = st.text_input("🔍 搜索球队", placeholder="输入球队名称...")
    if search:
        df = df[df["球队"].str.contains(search, case=False, na=False)]

    st.dataframe(df, use_container_width=True, hide_index=True)

    top_n = st.slider("显示 Top N", 10, 50, 20)
    fig = go.Figure(go.Bar(
        x=df["Elo评分"].head(top_n),
        y=df["球队"].head(top_n),
        orientation="h",
        marker_color="#1976D2",
    ))
    fig.update_layout(
        title=f"Elo 评分 Top {top_n}",
        xaxis_title="Elo", yaxis_title="",
        height=max(400, top_n * 25),
        yaxis=dict(autorange="reversed"),
    )
    st.plotly_chart(fig, use_container_width=True)


# ─────────────────────────────────────────────────────────────
# 页面：积分榜
# ─────────────────────────────────────────────────────────────

def page_standings():
    st.header("📋 小组积分榜")

    groups = db.get_all_groups("WC")
    if not groups:
        st.info("暂无积分榜数据。请先点击「联网更新」获取最新赛程和积分。")
        if st.button("📦 加载模拟积分榜"):
            _generate_mock_standings()
            st.rerun()
        return

    for grp in groups:
        st.subheader(f"{grp} 组")
        rows = db.get_standings("WC", grp)
        if rows:
            df = pd.DataFrame(rows)
            df = df[["team", "played", "won", "drawn", "lost",
                      "goals_for", "goals_against", "goal_diff", "points"]]
            df.columns = ["球队", "场", "胜", "平", "负", "进球", "失球", "净胜球", "积分"]
            st.dataframe(df, use_container_width=True, hide_index=True)
        st.markdown("")


def _generate_mock_standings():
    import random
    random.seed(42)
    groups = {
        "A": ["阿根廷", "墨西哥", "波兰", "沙特阿拉伯"],
        "B": ["英格兰", "日本", "厄瓜多尔", "哥斯达黎加"],
        "C": ["荷兰", "美国", "塞内加尔", "卡塔尔"],
        "D": ["西班牙", "丹麦", "加拿大", "澳大利亚"],
        "E": ["德国", "韩国", "瑞士", "伊朗"],
        "F": ["法国", "摩洛哥", "克罗地亚", "加纳"],
        "G": ["巴西", "塞尔维亚", "喀麦隆", "突尼斯"],
        "H": ["葡萄牙", "乌拉圭", "比利时", "威尔士"],
    }
    standings = []
    for grp, teams in groups.items():
        for team in teams:
            played = 2
            won = random.randint(0, 2)
            drawn = random.randint(0, 2 - won)
            lost = played - won - drawn
            gf = won * 2 + drawn + random.randint(0, 2)
            ga = lost * 2 + drawn + random.randint(0, 1)
            standings.append({
                "competition": "WC", "grp": grp, "team": team,
                "played": played, "won": won, "drawn": drawn, "lost": lost,
                "goals_for": gf, "goals_against": ga,
                "goal_diff": gf - ga, "points": won * 3 + drawn,
            })
    db.upsert_standings(standings)


# ─────────────────────────────────────────────────────────────
# 页面：价值投注
# ─────────────────────────────────────────────────────────────

def page_value_bets(selected_date: str):
    st.header("💡 价值投注分析")
    st.caption("模型概率显著高于赔率隐含概率的比赛（仅供娱乐参考）")

    vbs = find_value_bets(selected_date)
    if not vbs:
        st.info("今日暂无明显价值投注。")
        return

    for vb in vbs:
        st.info(
            f"**{vb['home_team']} vs {vb['away_team']}** — "
            f"推荐 **{vb['best_side_zh']}**，价值优势 {vb['edge']*100:.1f}%  "
            f"(模型 {vb['model_prob']*100:.1f}% vs 赔率隐含 {vb['implied_prob']*100:.1f}%)"
        )


# ─────────────────────────────────────────────────────────────
# 页面：虚拟投注
# ─────────────────────────────────────────────────────────────

def page_betting(selected_date: str):
    st.header("💰 虚拟投注中心")
    st.caption("使用赠送的虚拟货币模拟投注，次日查看结果。仅供娱乐！")

    # 账户概览
    portfolio = get_portfolio_summary()
    c1, c2, c3, c4, c5 = st.columns(5)
    with c1:
        st.metric("💳 当前余额", f"{portfolio['balance']:,.0f}")
    with c2:
        pnl = portfolio["pnl"]
        st.metric("📈 总盈亏", f"{pnl:+,.0f}",
                   delta=f"{pnl:+,.0f}",
                   delta_color="normal" if pnl >= 0 else "inverse")
    with c3:
        st.metric("🎯 胜率", f"{portfolio['win_rate']}%")
    with c4:
        st.metric("📊 总投注", f"{portfolio['total_bets']} 笔")
    with c5:
        st.metric("⏳ 待结算", f"{portfolio['pending']} 笔")

    st.markdown("---")

    # 下注区域
    st.subheader("🎫 选择比赛下注")

    predictions = db.get_predictions_for_date(selected_date)
    if not predictions:
        # 也尝试获取未来比赛
        predictions = db.get_predictions_for_date()

    if not predictions:
        st.info("暂无可投注的比赛。请先在「比赛预测」页面获取数据。")
        return

    for pred in predictions:
        match_id = pred.get("id")
        home = pred.get("home_team", "?")
        away = pred.get("away_team", "?")
        stage = pred.get("stage", "")
        match_time = pred.get("match_time", "")
        status = pred.get("status", "scheduled")

        win_p  = pred.get("win_prob", 0) or 0
        draw_p = pred.get("draw_prob", 0) or 0
        lose_p = pred.get("lose_prob", 0) or 0
        pred_hs = pred.get("predicted_home_score", 0) or 0
        pred_as = pred.get("predicted_away_score", 0) or 0

        if status == "finished":
            continue  # 已完赛不再投注

        with st.container():
            st.markdown(f"**{home}** vs **{away}**")
            st.caption(f"{stage} | {match_time} | AI预测 {pred_hs}:{pred_as}")

            # 获取赔率
            odds_data = db.get_latest_odds(match_id)
            if odds_data:
                home_odds = odds_data["home_odds"]
                draw_odds = odds_data["draw_odds"]
                away_odds = odds_data["away_odds"]
            else:
                # 用概率反推
                home_odds = round(1 / win_p, 2) if win_p > 0.01 else 50
                draw_odds = round(1 / draw_p, 2) if draw_p > 0.01 else 50
                away_odds = round(1 / lose_p, 2) if lose_p > 0.01 else 50

            bc1, bc2, bc3 = st.columns(3)
            bet_key = f"bet_{match_id}"

            with bc1:
                st.markdown(f"🏠 **主胜** {home}")
                st.caption(f"赔率 {home_odds:.2f} | 概率 {win_p*100:.0f}%")
            with bc2:
                st.markdown(f"🤝 **平局**")
                st.caption(f"赔率 {draw_odds:.2f} | 概率 {draw_p*100:.0f}%")
            with bc3:
                st.markdown(f"✈️ **客胜** {away}")
                st.caption(f"赔率 {away_odds:.2f} | 概率 {lose_p*100:.0f}%")

            # 下注表单
            fc1, fc2, fc3 = st.columns([2, 1, 1])
            with fc1:
                bet_choice = st.selectbox(
                    "选择方向",
                    ["主胜", "平局", "客胜"],
                    key=f"choice_{match_id}",
                )
            with fc2:
                stake = st.number_input(
                    "金额",
                    min_value=10, max_value=5000, value=100, step=50,
                    key=f"stake_{match_id}",
                )
            with fc3:
                st.markdown("<br>", unsafe_allow_html=True)
                if st.button(f"下注", key=f"submit_{match_id}"):
                    bet_type_map = {"主胜": "home", "平局": "draw", "客胜": "away"}
                    result = place_virtual_bet(
                        match_id=match_id,
                        bet_type=bet_type_map[bet_choice],
                        stake=stake,
                    )
                    if result["success"]:
                        st.success(result["message"])
                    else:
                        st.error(result["message"])

            # ── 比分预测投注 ──
            with st.expander(f"🎯 比分预测投注 — {home} vs {away}", expanded=False):
                score_table = get_score_odds_table(match_id)
                if score_table:
                    st.caption("基于泊松分布计算的比分概率与赔率（命中难度高，赔率丰厚）")

                    # 显示比分赔率网格
                    cols_per_row = 5
                    for row_start in range(0, min(len(score_table), 15), cols_per_row):
                        row_items = score_table[row_start:row_start + cols_per_row]
                        cols = st.columns(cols_per_row)
                        for idx, col in enumerate(cols):
                            if idx < len(row_items):
                                item = row_items[idx]
                                with col:
                                    st.markdown(
                                        f"<div style='text-align:center;padding:8px;"
                                        f"border:1px solid #ddd;border-radius:8px;"
                                        f"background:#f8f9fa;margin-bottom:4px'>"
                                        f"<b style='font-size:18px'>{item['score']}</b><br>"
                                        f"<span style='color:#666'>概率 {item['prob']}%</span><br>"
                                        f"<b style='color:#1976D2'>赔率 {item['odds']}</b>"
                                        f"</div>",
                                        unsafe_allow_html=True,
                                    )

                    st.markdown("")

                    # 比分下注表单
                    sc1, sc2, sc3 = st.columns([2, 1, 1])
                    with sc1:
                        score_options = [f"{s['score']}  (赔率 {s['odds']}, 概率 {s['prob']}%)"
                                         for s in score_table[:15]]
                        score_choice = st.selectbox(
                            "选择比分",
                            score_options,
                            key=f"score_choice_{match_id}",
                        )
                        # 提取纯比分
                        selected_score = score_choice.split(" ")[0]
                    with sc2:
                        score_stake = st.number_input(
                            "金额",
                            min_value=10, max_value=2000, value=50, step=10,
                            key=f"score_stake_{match_id}",
                            help="比分投注上限 2000 币",
                        )
                    with sc3:
                        st.markdown("<br>", unsafe_allow_html=True)
                        if st.button("🎯 比分下注", key=f"score_submit_{match_id}"):
                            if score_stake > 2000:
                                st.error("比分投注单笔上限 2000 币")
                            else:
                                result = place_score_bet(
                                    match_id=match_id,
                                    score=selected_score,
                                    stake=score_stake,
                                )
                                if result["success"]:
                                    st.success(result["message"])
                                else:
                                    st.error(result["message"])

                    # 自定义比分
                    st.markdown("")
                    cc1, cc2, cc3 = st.columns([2, 1, 1])
                    with cc1:
                        custom_score = st.text_input(
                            "自定义比分",
                            placeholder="如 3:2",
                            key=f"custom_score_{match_id}",
                            help="输入不在列表中的比分",
                        )
                    with cc2:
                        custom_stake = st.number_input(
                            "金额",
                            min_value=10, max_value=2000, value=50, step=10,
                            key=f"custom_stake_{match_id}",
                        )
                    with cc3:
                        st.markdown("<br>", unsafe_allow_html=True)
                        if st.button("🎯 自定义下注", key=f"custom_submit_{match_id}"):
                            if custom_score and ":" in custom_score:
                                result = place_score_bet(
                                    match_id=match_id,
                                    score=custom_score.strip(),
                                    stake=custom_stake,
                                )
                                if result["success"]:
                                    st.success(result["message"])
                                else:
                                    st.error(result["message"])
                            else:
                                st.error("请输入有效比分，如 3:2")
                else:
                    st.info("暂无比分赔率数据，请先生成预测。")

            # 显示该场已有投注
            existing = db.get_bets_for_match(match_id)
            if existing:
                for b in existing:
                    if b["bet_type"] == "score":
                        score_val = b.get("note", "").split("|")[0]
                        label = f"比分 {score_val}"
                    else:
                        label = BET_TYPE_LABELS.get(b["bet_type"], b["bet_type"])
                    status_icon = {"pending": "⏳", "won": "✅", "lost": "❌"}.get(b["status"], "")
                    st.caption(
                        f"{status_icon} 已投 {label} {b['stake']:.0f}币 @ {b['odds']:.2f}"
                        + (f" → 盈利 {b['profit']:+,.0f}" if b["status"] in ("won", "lost") else "")
                    )

            st.markdown("---")

    # 历史记录
    st.subheader("📜 投注记录")
    all_bets = db.get_all_bets(limit=30)
    if all_bets:
        rows = []
        for b in all_bets:
            if b["bet_type"] == "score":
                score_val = b.get("note", "").split("|")[0]
                label = f"比分 {score_val}"
            else:
                label = BET_TYPE_LABELS.get(b["bet_type"], b["bet_type"])
            status_zh = {"pending": "⏳ 待结算", "won": "✅ 中奖", "lost": "❌ 未中"}.get(b["status"], b["status"])
            score_str = ""
            if b["home_score"] is not None and b["away_score"] is not None:
                score_str = f"{b['home_score']}:{b['away_score']}"
            rows.append({
                "比赛": f"{b['home_team']} vs {b['away_team']}",
                "比分": score_str,
                "方向": label,
                "金额": f"{b['stake']:.0f}",
                "赔率": f"{b['odds']:.2f}",
                "状态": status_zh,
                "盈亏": f"{b['profit']:+.0f}" if b["status"] in ("won", "lost") else "-",
                "时间": b.get("created_at", "")[:16],
            })
        df = pd.DataFrame(rows)
        st.dataframe(df, use_container_width=True, hide_index=True)
    else:
        st.caption("暂无投注记录")


# ─────────────────────────────────────────────────────────────
# 主入口
# ─────────────────────────────────────────────────────────────

def main():
    selected_date = render_sidebar()

    st.markdown("> **免责声明：本系统仅用于体育娱乐分析，不构成投注建议。**")

    tab_pred, tab_bet, tab_rank, tab_stand, tab_value, tab_output = st.tabs([
        "📅 比赛预测", "💰 虚拟投注", "🏆 FIFA排名",
        "📋 积分榜", "💡 价值投注", "📂 输出文件"
    ])

    with tab_pred:
        page_predictions(selected_date)

    with tab_bet:
        page_betting(selected_date)

    with tab_rank:
        page_rankings()

    with tab_stand:
        page_standings()

    with tab_value:
        page_value_bets(selected_date)

    with tab_output:
        _render_outputs()


def _render_outputs():
    st.header("📂 输出文件下载")

    report_path = OUTPUT_DIR / "daily_report.md"
    csv_path    = OUTPUT_DIR / "predictions.csv"
    social_path = OUTPUT_DIR / "social_posts.md"

    c1, c2, c3 = st.columns(3)
    with c1:
        if report_path.exists():
            with open(report_path, "r", encoding="utf-8") as f:
                st.download_button("📄 下载日报 (MD)", f.read(),
                                   file_name="daily_report.md", mime="text/markdown")
            st.caption(f"更新: {datetime.fromtimestamp(report_path.stat().st_mtime).strftime('%H:%M:%S')}")
        else:
            st.caption("日报未生成")
    with c2:
        if csv_path.exists():
            with open(csv_path, "r", encoding="utf-8") as f:
                st.download_button("📊 下载预测表 (CSV)", f.read(),
                                   file_name="predictions.csv", mime="text/csv")
            st.caption(f"更新: {datetime.fromtimestamp(csv_path.stat().st_mtime).strftime('%H:%M:%S')}")
        else:
            st.caption("CSV 未生成")
    with c3:
        if social_path.exists():
            with open(social_path, "r", encoding="utf-8") as f:
                st.download_button("📱 下载社媒文案 (MD)", f.read(),
                                   file_name="social_posts.md", mime="text/markdown")
            st.caption(f"更新: {datetime.fromtimestamp(social_path.stat().st_mtime).strftime('%H:%M:%S')}")
        else:
            st.caption("文案未生成")


if __name__ == "__main__":
    main()
