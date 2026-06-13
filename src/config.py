"""
配置管理模块
从 .env 文件加载 API Key，并提供全局配置常量。
支持免费数据源（无需 API Key 也能联网获取真实数据）。
"""
import os
from pathlib import Path
from dotenv import load_dotenv

# ── 加载 .env ──────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

# ── API Keys（可选，不填也能用免费源） ────────────────────
FOOTBALL_DATA_API_KEY = os.getenv("FOOTBALL_DATA_API_KEY", "")
API_FOOTBALL_KEY       = os.getenv("API_FOOTBALL_KEY", "")
THE_ODDS_API_KEY       = os.getenv("THE_ODDS_API_KEY", "")
SPORTMONKS_API_KEY     = os.getenv("SPORTMONKS_API_KEY", "")
OPENAI_API_KEY         = os.getenv("OPENAI_API_KEY", "")

# ── 调度配置 ────────────────────────────────────────────────
DAILY_UPDATE_HOUR   = int(os.getenv("DAILY_UPDATE_HOUR", "8"))
DAILY_UPDATE_MINUTE = int(os.getenv("DAILY_UPDATE_MINUTE", "0"))

# ── 文件路径 ────────────────────────────────────────────────
DB_PATH        = BASE_DIR / "worldcup.db"
MOCK_DATA_PATH = BASE_DIR / "mock_data.json"
OUTPUT_DIR     = BASE_DIR / "outputs"
OUTPUT_DIR.mkdir(exist_ok=True)

# ── 是否使用 Mock 数据（仅当所有 API 都不可用时） ────────
USE_MOCK = not any([FOOTBALL_DATA_API_KEY, API_FOOTBALL_KEY, THE_ODDS_API_KEY])

# ── 免费数据源端点 ─────────────────────────────────────────
# football-data.org 免费 API（需要注册获取免费 token，填入 .env）
FD_BASE = "https://api.football-data.org/v4"

# 世界杯及主要联赛竞赛代码（football-data.org）
COMPETITIONS = {
    "WC":  2000,  # FIFA World Cup
    "PL":  2021,  # Premier League
    "PD":  2014,  # La Liga
    "BL1": 2002,  # Bundesliga
    "SA":  2019,  # Serie A
    "FL1": 2015,  # Ligue 1
    "CL":  2001,  # Champions League
    "EC":  2016,  # European Championship
    "WCQ": 2138,  # World Cup Qualifiers
}

# TheSportsDB 免费 API（无需认证）
THESPORTSDB_BASE  = "https://www.thesportsdb.com/api/v2/json"
THESPORTSDB_KEY   = os.getenv("THESPORTSDB_KEY", "free")  # 'free' 即可

# ── Elo 默认值 ─────────────────────────────────────────────
DEFAULT_ELO = 1500.0
K_FACTOR    = 32.0

# ── FIFA 排名 (2025年4月更新，用作 Elo 基础) ────────────
# 来源：https://www.fifa.com/fifa-world-ranking/men
FIFA_RANKINGS = {
    "阿根廷":     {"rank": 1,  "points": 1867.25},
    "法国":       {"rank": 2,  "points": 1859.78},
    "西班牙":     {"rank": 3,  "points": 1835.67},
    "英格兰":     {"rank": 4,  "points": 1810.72},
    "巴西":       {"rank": 5,  "points": 1786.55},
    "比利时":     {"rank": 6,  "points": 1770.35},
    "荷兰":       {"rank": 7,  "points": 1747.83},
    "葡萄牙":     {"rank": 8,  "points": 1738.51},
    "德国":       {"rank": 9,  "points": 1719.82},
    "克罗地亚":   {"rank": 10, "points": 1712.28},
    "意大利":     {"rank": 11, "points": 1702.10},
    "哥伦比亚":   {"rank": 12, "points": 1693.36},
    "乌拉圭":     {"rank": 13, "points": 1685.55},
    "美国":       {"rank": 14, "points": 1676.94},
    "墨西哥":     {"rank": 15, "points": 1660.44},
    "摩洛哥":     {"rank": 16, "points": 1658.72},
    "日本":       {"rank": 17, "points": 1649.39},
    "瑞士":       {"rank": 18, "points": 1643.69},
    "塞内加尔":   {"rank": 19, "points": 1635.10},
    "伊朗":       {"rank": 20, "points": 1630.83},
    "韩国":       {"rank": 21, "points": 1622.67},
    "丹麦":       {"rank": 22, "points": 1615.41},
    "澳大利亚":   {"rank": 23, "points": 1608.52},
    "波兰":       {"rank": 24, "points": 1601.73},
    "塞尔维亚":   {"rank": 25, "points": 1598.47},
    "奥地利":     {"rank": 26, "points": 1591.29},
    "土耳其":     {"rank": 27, "points": 1584.38},
    "乌克兰":     {"rank": 28, "points": 1578.84},
    "瑞典":       {"rank": 29, "points": 1567.15},
    "匈牙利":     {"rank": 30, "points": 1562.33},
    "苏格兰":     {"rank": 31, "points": 1555.67},
    "秘鲁":       {"rank": 32, "points": 1548.16},
    "威尔士":     {"rank": 33, "points": 1540.00},
    "突尼斯":     {"rank": 34, "points": 1535.27},
    "厄瓜多尔":   {"rank": 35, "points": 1527.96},
    "加纳":       {"rank": 36, "points": 1521.41},
    "尼日利亚":   {"rank": 37, "points": 1514.50},
    "喀麦隆":     {"rank": 38, "points": 1508.83},
    "加拿大":     {"rank": 39, "points": 1501.48},
    "埃及":       {"rank": 40, "points": 1497.69},
    "哥斯达黎加": {"rank": 45, "points": 1460.00},
    "沙特阿拉伯": {"rank": 56, "points": 1400.00},
    "卡塔尔":     {"rank": 58, "points": 1385.00},
}

# ── 由 FIFA 积分换算 Elo 评分 ─────────────────────────────
def _fifa_to_elo(points: float) -> float:
    """将 FIFA 积分近似映射到 Elo 区间 (1400~2200)。"""
    return 1200 + points * 0.55

INITIAL_ELO: dict[str, float] = {}
for _team, _info in FIFA_RANKINGS.items():
    INITIAL_ELO[_team] = round(_fifa_to_elo(_info["points"]), 1)
