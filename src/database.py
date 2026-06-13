"""
SQLite 数据库模块
管理比赛、赔率、预测结果、FIFA 排名、小组积分榜的持久化存储。
"""
import sqlite3
import json
from datetime import datetime
from contextlib import contextmanager
from pathlib import Path

from src.config import DB_PATH


# ─────────────────────────────────────────────────────────────
# 连接管理
# ─────────────────────────────────────────────────────────────

@contextmanager
def get_conn():
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    with get_conn() as conn:
        conn.executescript(_SCHEMA_SQL)


# ─────────────────────────────────────────────────────────────
# 比赛 CRUD
# ─────────────────────────────────────────────────────────────

def upsert_match(match: dict) -> int:
    sql = """
    INSERT INTO matches (external_id, home_team, away_team, match_time,
                         stage, venue, home_score, away_score, status,
                         competition, updated_at)
    VALUES (:external_id, :home_team, :away_team, :match_time,
            :stage, :venue, :home_score, :away_score, :status,
            :competition, :now)
    ON CONFLICT(external_id) DO UPDATE SET
        home_team   = excluded.home_team,
        away_team   = excluded.away_team,
        match_time  = excluded.match_time,
        stage       = excluded.stage,
        venue       = excluded.venue,
        home_score  = excluded.home_score,
        away_score  = excluded.away_score,
        status      = excluded.status,
        competition = excluded.competition,
        updated_at  = excluded.updated_at
    """
    params = {
        "external_id": match.get("external_id", ""),
        "home_team":   match["home_team"],
        "away_team":   match["away_team"],
        "match_time":  match.get("match_time", ""),
        "stage":       match.get("stage", ""),
        "venue":       match.get("venue", ""),
        "home_score":  match.get("home_score"),
        "away_score":  match.get("away_score"),
        "status":      match.get("status", "scheduled"),
        "competition": match.get("competition", ""),
        "now":         datetime.now().isoformat(),
    }
    with get_conn() as conn:
        conn.execute(sql, params)
        row = conn.execute(
            "SELECT id FROM matches WHERE external_id = ?",
            (params["external_id"],)
        ).fetchone()
        return row["id"]


def get_matches_for_date(date_str: str | None = None) -> list[dict]:
    if date_str is None:
        date_str = datetime.now().strftime("%Y-%m-%d")
    sql = """
    SELECT * FROM matches
    WHERE date(match_time) = ?
    ORDER BY match_time
    """
    with get_conn() as conn:
        rows = conn.execute(sql, (date_str,)).fetchall()
        return [dict(r) for r in rows]


def get_today_matches(date_str: str | None = None) -> list[dict]:
    """兼容旧接口。"""
    return get_matches_for_date(date_str)


def get_all_matches() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM matches ORDER BY match_time").fetchall()
        return [dict(r) for r in rows]


def get_upcoming_matches(days: int = 7) -> list[dict]:
    """获取未来 N 天的所有比赛。"""
    sql = """
    SELECT * FROM matches
    WHERE date(match_time) BETWEEN date('now', 'localtime')
      AND date('now', 'localtime', '+' || ? || ' days')
      AND status = 'scheduled'
    ORDER BY match_time
    """
    with get_conn() as conn:
        rows = conn.execute(sql, (days,)).fetchall()
        return [dict(r) for r in rows]


# ─────────────────────────────────────────────────────────────
# 赔率 CRUD
# ─────────────────────────────────────────────────────────────

def upsert_odds(match_id: int, bookmaker: str, home_odds: float,
                draw_odds: float, away_odds: float, ts: str | None = None):
    ts = ts or datetime.now().isoformat()
    sql = """
    INSERT INTO odds (match_id, bookmaker, home_odds, draw_odds, away_odds, recorded_at)
    VALUES (?, ?, ?, ?, ?, ?)
    """
    with get_conn() as conn:
        conn.execute(sql, (match_id, bookmaker, home_odds, draw_odds, away_odds, ts))


def get_odds_for_match(match_id: int) -> list[dict]:
    sql = "SELECT * FROM odds WHERE match_id = ? ORDER BY recorded_at DESC"
    with get_conn() as conn:
        rows = conn.execute(sql, (match_id,)).fetchall()
        return [dict(r) for r in rows]


def get_latest_odds(match_id: int) -> dict | None:
    rows = get_odds_for_match(match_id)
    return rows[0] if rows else None


# ─────────────────────────────────────────────────────────────
# 预测结果 CRUD
# ─────────────────────────────────────────────────────────────

def upsert_prediction(match_id: int, pred: dict):
    sql = """
    INSERT INTO predictions (match_id, win_prob, draw_prob, lose_prob,
                             predicted_home_score, predicted_away_score,
                             upset_index, analysis_zh, social_post,
                             model_version, created_at)
    VALUES (:match_id, :win_prob, :draw_prob, :lose_prob,
            :predicted_home_score, :predicted_away_score,
            :upset_index, :analysis_zh, :social_post,
            :model_version, :now)
    ON CONFLICT(match_id) DO UPDATE SET
        win_prob             = excluded.win_prob,
        draw_prob            = excluded.draw_prob,
        lose_prob            = excluded.lose_prob,
        predicted_home_score = excluded.predicted_home_score,
        predicted_away_score = excluded.predicted_away_score,
        upset_index          = excluded.upset_index,
        analysis_zh          = excluded.analysis_zh,
        social_post          = excluded.social_post,
        model_version        = excluded.model_version,
        created_at           = excluded.created_at
    """
    params = {
        "match_id":             match_id,
        "win_prob":             pred.get("win_prob", 0.0),
        "draw_prob":            pred.get("draw_prob", 0.0),
        "lose_prob":            pred.get("lose_prob", 0.0),
        "predicted_home_score": pred.get("predicted_home_score", 0),
        "predicted_away_score": pred.get("predicted_away_score", 0),
        "upset_index":          pred.get("upset_index", 0.0),
        "analysis_zh":          pred.get("analysis_zh", ""),
        "social_post":          pred.get("social_post", ""),
        "model_version":        pred.get("model_version", "v1"),
        "now":                  datetime.now().isoformat(),
    }
    with get_conn() as conn:
        conn.execute(sql, params)


def get_predictions_for_date(date_str: str | None = None) -> list[dict]:
    if date_str is None:
        date_str = datetime.now().strftime("%Y-%m-%d")
    sql = """
    SELECT m.*, p.win_prob, p.draw_prob, p.lose_prob,
           p.predicted_home_score, p.predicted_away_score,
           p.upset_index, p.analysis_zh, p.social_post, p.model_version
    FROM matches m
    LEFT JOIN predictions p ON m.id = p.match_id
    WHERE date(m.match_time) = ?
    ORDER BY m.match_time
    """
    with get_conn() as conn:
        rows = conn.execute(sql, (date_str,)).fetchall()
        return [dict(r) for r in rows]


# ─────────────────────────────────────────────────────────────
# 球队近期战绩
# ─────────────────────────────────────────────────────────────

def upsert_recent_form(team: str, last5: list[str]):
    sql = """
    INSERT INTO team_form (team, last5_json, updated_at)
    VALUES (?, ?, ?)
    ON CONFLICT(team) DO UPDATE SET
        last5_json = excluded.last5_json,
        updated_at = excluded.updated_at
    """
    with get_conn() as conn:
        conn.execute(sql, (team, json.dumps(last5), datetime.now().isoformat()))


def get_recent_form(team: str) -> list[str]:
    sql = "SELECT last5_json FROM team_form WHERE team = ?"
    with get_conn() as conn:
        row = conn.execute(sql, (team,)).fetchone()
        if row:
            return json.loads(row["last5_json"])
        return []


# ─────────────────────────────────────────────────────────────
# 伤病信息
# ─────────────────────────────────────────────────────────────

def upsert_injuries(team: str, injuries: list[dict]):
    sql = """
    INSERT INTO injuries (team, injuries_json, updated_at)
    VALUES (?, ?, ?)
    ON CONFLICT(team) DO UPDATE SET
        injuries_json = excluded.injuries_json,
        updated_at    = excluded.updated_at
    """
    with get_conn() as conn:
        conn.execute(sql, (team, json.dumps(injuries, ensure_ascii=False),
                           datetime.now().isoformat()))


def get_injuries(team: str) -> list[dict]:
    sql = "SELECT injuries_json FROM injuries WHERE team = ?"
    with get_conn() as conn:
        row = conn.execute(sql, (team,)).fetchone()
        if row:
            return json.loads(row["injuries_json"])
        return []


# ─────────────────────────────────────────────────────────────
# FIFA 排名
# ─────────────────────────────────────────────────────────────

def upsert_rankings(rankings: list[dict]):
    """
    批量更新 FIFA 排名。
    rankings: [{"team": "阿根廷", "rank": 1, "points": 1867.25, "elo": 2226.9}, ...]
    """
    sql = """
    INSERT INTO rankings (team, rank, points, elo, updated_at)
    VALUES (:team, :rank, :points, :elo, :now)
    ON CONFLICT(team) DO UPDATE SET
        rank       = excluded.rank,
        points     = excluded.points,
        elo        = excluded.elo,
        updated_at = excluded.updated_at
    """
    now = datetime.now().isoformat()
    with get_conn() as conn:
        for r in rankings:
            conn.execute(sql, {**r, "now": now})


def get_all_rankings() -> list[dict]:
    sql = "SELECT * FROM rankings ORDER BY rank"
    with get_conn() as conn:
        rows = conn.execute(sql).fetchall()
        return [dict(r) for r in rows]


def get_ranking(team: str) -> dict | None:
    sql = "SELECT * FROM rankings WHERE team = ?"
    with get_conn() as conn:
        row = conn.execute(sql, (team,)).fetchone()
        return dict(row) if row else None


# ─────────────────────────────────────────────────────────────
# 小组积分榜
# ─────────────────────────────────────────────────────────────

def upsert_standings(standings: list[dict]):
    """
    批量更新小组积分榜。
    standings: [{"group": "A", "team": "...", "played": 2, "won": 1, ...}, ...]
    """
    sql = """
    INSERT INTO standings (competition, grp, team, played, won, drawn, lost,
                           goals_for, goals_against, goal_diff, points, updated_at)
    VALUES (:competition, :grp, :team, :played, :won, :drawn, :lost,
            :goals_for, :goals_against, :goal_diff, :points, :now)
    ON CONFLICT(competition, grp, team) DO UPDATE SET
        played        = excluded.played,
        won           = excluded.won,
        drawn         = excluded.drawn,
        lost          = excluded.lost,
        goals_for     = excluded.goals_for,
        goals_against = excluded.goals_against,
        goal_diff     = excluded.goal_diff,
        points        = excluded.points,
        updated_at    = excluded.updated_at
    """
    now = datetime.now().isoformat()
    with get_conn() as conn:
        for s in standings:
            conn.execute(sql, {**s, "now": now})


def get_standings(competition: str = "WC", group: str | None = None) -> list[dict]:
    if group:
        sql = "SELECT * FROM standings WHERE competition = ? AND grp = ? ORDER BY points DESC, goal_diff DESC"
        params = (competition, group)
    else:
        sql = "SELECT * FROM standings WHERE competition = ? ORDER BY grp, points DESC, goal_diff DESC"
        params = (competition,)
    with get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]


def get_all_groups(competition: str = "WC") -> list[str]:
    """获取所有小组名称。"""
    sql = "SELECT DISTINCT grp FROM standings WHERE competition = ? ORDER BY grp"
    with get_conn() as conn:
        rows = conn.execute(sql, (competition,)).fetchall()
        return [r["grp"] for r in rows]


# ─────────────────────────────────────────────────────────────
# 虚拟钱包
# ─────────────────────────────────────────────────────────────

INITIAL_BALANCE = 10000.0

def get_wallet() -> dict:
    """获取钱包信息，不存在则初始化。"""
    sql = "SELECT * FROM wallet WHERE id = 1"
    with get_conn() as conn:
        row = conn.execute(sql).fetchone()
        if row:
            return dict(row)
        # 初始化
        now = datetime.now().isoformat()
        conn.execute(
            "INSERT INTO wallet (id, balance, total_bet, total_won, total_lost, updated_at) VALUES (1, ?, 0, 0, 0, ?)",
            (INITIAL_BALANCE, now)
        )
        return {"id": 1, "balance": INITIAL_BALANCE, "total_bet": 0,
                "total_won": 0, "total_lost": 0, "updated_at": now}


def update_wallet_balance(delta: float):
    """更新钱包余额。"""
    now = datetime.now().isoformat()
    with get_conn() as conn:
        conn.execute(
            "UPDATE wallet SET balance = balance + ?, updated_at = ? WHERE id = 1",
            (delta, now)
        )


def update_wallet_stats(bet_amount: float = 0, won: float = 0, lost: float = 0):
    """更新钱包统计。"""
    now = datetime.now().isoformat()
    with get_conn() as conn:
        conn.execute(
            """UPDATE wallet SET
               total_bet = total_bet + ?,
               total_won = total_won + ?,
               total_lost = total_lost + ?,
               updated_at = ?
            WHERE id = 1""",
            (bet_amount, won, lost, now)
        )


def reset_wallet():
    """重置钱包到初始状态。"""
    now = datetime.now().isoformat()
    with get_conn() as conn:
        conn.execute(
            """UPDATE wallet SET
               balance = ?, total_bet = 0, total_won = 0, total_lost = 0, updated_at = ?
            WHERE id = 1""",
            (INITIAL_BALANCE, now)
        )


# ─────────────────────────────────────────────────────────────
# 虚拟投注
# ─────────────────────────────────────────────────────────────

def place_bet(match_id: int, bet_type: str, stake: float, odds: float,
              note: str = "") -> int:
    """
    下注。
    bet_type: "home" / "draw" / "away"
    返回 bet_id。
    """
    now = datetime.now().isoformat()
    sql = """
    INSERT INTO bets (match_id, bet_type, stake, odds, status, payout, profit, created_at, note)
    VALUES (?, ?, ?, ?, 'pending', 0, 0, ?, ?)
    """
    with get_conn() as conn:
        cursor = conn.execute(sql, (match_id, bet_type, stake, odds, now, note))
        return cursor.lastrowid


def settle_bet(bet_id: int, won: bool, payout: float):
    """结算单笔投注。"""
    profit = payout - get_bet(bet_id)["stake"] if won else -get_bet(bet_id)["stake"]
    now = datetime.now().isoformat()
    status = "won" if won else "lost"
    sql = """
    UPDATE bets SET status = ?, payout = ?, profit = ?, settled_at = ? WHERE id = ?
    """
    with get_conn() as conn:
        conn.execute(sql, (status, payout, profit, now, bet_id))


def get_bet(bet_id: int) -> dict:
    sql = "SELECT * FROM bets WHERE id = ?"
    with get_conn() as conn:
        row = conn.execute(sql, (bet_id,)).fetchone()
        return dict(row) if row else {}


def get_pending_bets() -> list[dict]:
    """获取所有待结算的投注。"""
    sql = """
    SELECT b.*, m.home_team, m.away_team, m.home_score, m.away_score,
           m.status AS match_status, m.match_time, m.stage
    FROM bets b
    JOIN matches m ON b.match_id = m.id
    WHERE b.status = 'pending'
    ORDER BY b.created_at DESC
    """
    with get_conn() as conn:
        rows = conn.execute(sql).fetchall()
        return [dict(r) for r in rows]


def get_all_bets(limit: int = 50) -> list[dict]:
    """获取所有投注记录。"""
    sql = """
    SELECT b.*, m.home_team, m.away_team, m.home_score, m.away_score,
           m.status AS match_status, m.match_time, m.stage
    FROM bets b
    JOIN matches m ON b.match_id = m.id
    ORDER BY b.created_at DESC
    LIMIT ?
    """
    with get_conn() as conn:
        rows = conn.execute(sql, (limit,)).fetchall()
        return [dict(r) for r in rows]


def get_settled_bets(limit: int = 50) -> list[dict]:
    """获取已结算的投注记录。"""
    sql = """
    SELECT b.*, m.home_team, m.away_team, m.home_score, m.away_score,
           m.status AS match_status, m.match_time, m.stage
    FROM bets b
    JOIN matches m ON b.match_id = m.id
    WHERE b.status IN ('won', 'lost')
    ORDER BY b.settled_at DESC
    LIMIT ?
    """
    with get_conn() as conn:
        rows = conn.execute(sql, (limit,)).fetchall()
        return [dict(r) for r in rows]


def get_bets_for_match(match_id: int) -> list[dict]:
    """获取某场比赛的所有投注。"""
    sql = "SELECT * FROM bets WHERE match_id = ? ORDER BY created_at DESC"
    with get_conn() as conn:
        rows = conn.execute(sql, (match_id,)).fetchall()
        return [dict(r) for r in rows]


def get_bet_stats() -> dict:
    """获取投注统计概览。"""
    sql_total = "SELECT COUNT(*) as cnt, COALESCE(SUM(stake),0) as total_stake FROM bets"
    sql_won   = "SELECT COUNT(*) as cnt, COALESCE(SUM(profit),0) as total_profit FROM bets WHERE status='won'"
    sql_lost  = "SELECT COUNT(*) as cnt, COALESCE(SUM(profit),0) as total_loss FROM bets WHERE status='lost'"
    with get_conn() as conn:
        t = dict(conn.execute(sql_total).fetchone())
        w = dict(conn.execute(sql_won).fetchone())
        l = dict(conn.execute(sql_lost).fetchone())
        settled = w["cnt"] + l["cnt"]
        win_rate = w["cnt"] / settled * 100 if settled > 0 else 0
        return {
            "total_bets":    t["cnt"],
            "total_staked":  t["total_stake"],
            "won_count":     w["cnt"],
            "lost_count":    l["cnt"],
            "win_rate":      round(win_rate, 1),
            "net_profit":    round(w["total_profit"] + l["total_loss"], 2),
            "pending":       t["cnt"] - settled,
        }


# ─────────────────────────────────────────────────────────────
# Schema
# ─────────────────────────────────────────────────────────────

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS matches (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    external_id  TEXT UNIQUE NOT NULL DEFAULT '',
    home_team    TEXT NOT NULL,
    away_team    TEXT NOT NULL,
    match_time   TEXT NOT NULL,
    stage        TEXT DEFAULT '',
    venue        TEXT DEFAULT '',
    home_score   INTEGER,
    away_score   INTEGER,
    status       TEXT DEFAULT 'scheduled',
    competition  TEXT DEFAULT '',
    updated_at   TEXT
);

CREATE TABLE IF NOT EXISTS odds (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    match_id     INTEGER NOT NULL REFERENCES matches(id),
    bookmaker    TEXT DEFAULT 'avg',
    home_odds    REAL,
    draw_odds    REAL,
    away_odds    REAL,
    recorded_at  TEXT
);

CREATE TABLE IF NOT EXISTS predictions (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    match_id              INTEGER UNIQUE NOT NULL REFERENCES matches(id),
    win_prob              REAL,
    draw_prob             REAL,
    lose_prob             REAL,
    predicted_home_score  INTEGER,
    predicted_away_score  INTEGER,
    upset_index           REAL,
    analysis_zh           TEXT,
    social_post           TEXT,
    model_version         TEXT DEFAULT 'v1',
    created_at            TEXT
);

CREATE TABLE IF NOT EXISTS team_form (
    team        TEXT PRIMARY KEY,
    last5_json  TEXT,
    updated_at  TEXT
);

CREATE TABLE IF NOT EXISTS injuries (
    team           TEXT PRIMARY KEY,
    injuries_json  TEXT,
    updated_at     TEXT
);

CREATE TABLE IF NOT EXISTS rankings (
    team        TEXT PRIMARY KEY,
    rank        INTEGER,
    points      REAL,
    elo         REAL,
    updated_at  TEXT
);

CREATE TABLE IF NOT EXISTS standings (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    competition   TEXT NOT NULL DEFAULT 'WC',
    grp           TEXT NOT NULL DEFAULT '',
    team          TEXT NOT NULL,
    played        INTEGER DEFAULT 0,
    won           INTEGER DEFAULT 0,
    drawn         INTEGER DEFAULT 0,
    lost          INTEGER DEFAULT 0,
    goals_for     INTEGER DEFAULT 0,
    goals_against INTEGER DEFAULT 0,
    goal_diff     INTEGER DEFAULT 0,
    points        INTEGER DEFAULT 0,
    updated_at    TEXT,
    UNIQUE(competition, grp, team)
);

CREATE INDEX IF NOT EXISTS idx_matches_time ON matches(match_time);
CREATE INDEX IF NOT EXISTS idx_odds_match   ON odds(match_id);
CREATE INDEX IF NOT EXISTS idx_standings    ON standings(competition, grp);

CREATE TABLE IF NOT EXISTS wallet (
    id           INTEGER PRIMARY KEY CHECK (id = 1),
    balance      REAL DEFAULT 10000.0,
    total_bet    REAL DEFAULT 0.0,
    total_won    REAL DEFAULT 0.0,
    total_lost   REAL DEFAULT 0.0,
    updated_at   TEXT
);

CREATE TABLE IF NOT EXISTS bets (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    match_id     INTEGER NOT NULL REFERENCES matches(id),
    bet_type     TEXT NOT NULL,
    stake        REAL NOT NULL,
    odds         REAL NOT NULL,
    status       TEXT DEFAULT 'pending',
    payout       REAL DEFAULT 0.0,
    profit       REAL DEFAULT 0.0,
    settled_at   TEXT,
    created_at   TEXT,
    note         TEXT DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_bets_match  ON bets(match_id);
CREATE INDEX IF NOT EXISTS idx_bets_status ON bets(status);
"""
