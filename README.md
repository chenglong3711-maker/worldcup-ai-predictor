# ⚽ 世界杯 AI 娱乐预测日报系统

> **免责声明：本系统仅用于体育娱乐分析，不构成投注建议。**

一个基于 Python + Streamlit 的世界杯赛事 AI 预测系统，每日自动获取赛程与赔率数据，通过 Elo 评分、泊松分布和多因子模型生成胜平负概率、预测比分、爆冷指数及中文社媒文案。

## 功能特性

- **多源数据接入**：支持 football-data.org、API-Football、The Odds API、Sportmonks 等数据源
- **无 Key 演示模式**：未配置 API Key 时自动使用 `mock_data.json` 演示数据
- **AI 预测引擎**：Elo 排名差 + 近 5 场战绩 + 赔率隐含概率 + 伤病修正 + 泊松比分估计
- **可视化界面**：Streamlit 网页展示今日比赛、概率分布图、赔率走势
- **社媒文案生成**：自动生成抖音/小红书风格的赛前宣传文案
- **定时更新**：APScheduler 每日自动拉取数据并生成报告
- **输出文件**：Markdown 日报、CSV 预测表、社媒文案汇总

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 配置 API Key（可选）

```bash
cp .env.example .env
# 编辑 .env 填入你的 API Key
# 不填写则使用 Mock 演示数据
```

### 3. 启动应用

```bash
streamlit run app.py
```

浏览器将自动打开 `http://localhost:8501`。

## 项目结构

```
worldcup-ai-predictor/
├── app.py                  # Streamlit 主界面
├── requirements.txt        # Python 依赖
├── .env.example            # API Key 配置模板
├── mock_data.json          # 演示数据（8场比赛 + 赔率 + 战绩 + 伤病）
├── README.md               # 本文件
├── worldcup.db             # SQLite 数据库（自动生成）
├── outputs/                # 输出目录（自动生成）
│   ├── daily_report.md     # 每日预测报告
│   ├── predictions.csv     # 预测结果表
│   └── social_posts.md     # 社媒文案汇总
└── src/
    ├── __init__.py
    ├── config.py            # 配置管理
    ├── database.py          # SQLite 数据库模块
    ├── data_fetcher.py      # API 数据获取
    ├── predictor.py         # 预测引擎（Elo + 泊松 + 赔率）
    ├── odds_analyzer.py     # 赔率分析（变化趋势 / 价值投注）
    ├── report_generator.py  # 报告生成器
    ├── social_media.py      # 社媒文案生成
    └── scheduler.py         # APScheduler 定时任务
```

## 预测模型说明

本系统使用多因子融合模型：

1. **Elo 评分**：基于 FIFA 排名和 Elo 算法，衡量球队绝对实力
2. **近期战绩**：近 5 场 W/D/L 战绩计算状态因子（±10% 修正）
3. **赔率隐含概率**：欧赔转化为归一化概率，去除庄家抽水
4. **主/中立场修正**：世界杯默认中立场，主场时加 65 Elo
5. **伤病修正**：关键球员伤病造成 0~15% 的实力折损
6. **模型融合**：模型概率 60% + 赔率概率 40% 加权融合
7. **泊松分布**：从最终概率反推 λ 参数，估计各比分概率
8. **爆冷指数**：综合弱队赢面、状态差和平局概率的 0~1 指标

## 数据源配置

| 数据源 | 用途 | 免费额度 | 申请地址 |
|--------|------|---------|---------|
| football-data.org | 赛程、比分、球队 | 10次/分钟 | https://www.football-data.org |
| API-Football | 赛程、阵容、统计 | 100次/天 | https://www.api-football.com |
| The Odds API | 赔率数据 | 500次/月 | https://the-odds-api.com |
| Sportmonks | 阵容、伤病 | 付费 | https://sportmonks.com |

## 使用方式

### 手动操作

1. 点击侧边栏 **🔄 更新数据** 拉取最新赛程和赔率
2. 点击 **🤖 运行预测** 生成 AI 预测结果
3. 点击 **📄 生成全部报告** 输出日报、CSV 和文案

### 自动模式

点击侧边栏 **▶ 启动定时任务**，系统将在每天指定时间（默认 08:00）自动执行完整流程。

## 许可证

MIT License
