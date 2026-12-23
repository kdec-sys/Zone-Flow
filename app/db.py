"""SQLite storage layer: schema, helpers and first-run seeding."""
from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timezone

from .config import DB_PATH, IST
from . import seed_data

_local = threading.local()

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT UNIQUE,
    name TEXT NOT NULL DEFAULT '',
    avatar TEXT DEFAULT '',
    whatsapp TEXT UNIQUE,
    provider TEXT NOT NULL DEFAULT 'local',
    role TEXT NOT NULL DEFAULT 'admin',
    trial_ends_at TEXT,
    created_at TEXT NOT NULL,
    last_login_at TEXT
);
CREATE TABLE IF NOT EXISTS journal_trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL,
    qty REAL NOT NULL DEFAULT 0,
    entry REAL NOT NULL DEFAULT 0,
    exit REAL NOT NULL DEFAULT 0,
    from_date TEXT NOT NULL,
    to_date TEXT NOT NULL,
    setup TEXT DEFAULT '',
    habit TEXT DEFAULT '',
    note TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS videos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    description TEXT DEFAULT '',
    duration TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    url TEXT DEFAULT '',
    sort INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS video_progress (
    user_id INTEGER NOT NULL,
    video_id INTEGER NOT NULL,
    completed INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, video_id)
);
CREATE TABLE IF NOT EXISTS community_posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL,
    hidden INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS community_comments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL,
    hidden INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (post_id) REFERENCES community_posts(id) ON DELETE CASCADE,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS community_likes (
    post_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (post_id, user_id)
);
CREATE TABLE IF NOT EXISTS blog_posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    excerpt TEXT DEFAULT '',
    body TEXT DEFAULT '',
    tags TEXT DEFAULT '',
    cover TEXT DEFAULT '',
    published_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'published'
);
CREATE TABLE IF NOT EXISTS universe (
    symbol TEXT PRIMARY KEY,
    sector TEXT NOT NULL,
    base_price REAL NOT NULL,
    adr_pct REAL NOT NULL DEFAULT 1.8,
    active INTEGER NOT NULL DEFAULT 1,
    instrument_key TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS analytics_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    path TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'pageview',
    user_id INTEGER,
    created_at TEXT NOT NULL,
    meta TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_trades_user ON journal_trades(user_id);
CREATE INDEX IF NOT EXISTS idx_events_created ON analytics_events(created_at);
"""

# Tables from earlier builds that are no longer part of ZONEFLOW local.
LEGACY_TABLES = ("sessions", "otp_codes", "subscriptions", "changelog", "testimonials")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime | None = None) -> str:
    dt = dt or utcnow()
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def parse_iso(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def now_ist() -> datetime:
    return datetime.now(IST)


def get_db() -> sqlite3.Connection:
    conn = getattr(_local, "conn", None)
    if conn is None:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(DB_PATH), check_same_thread=False, timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        _local.conn = conn
    return conn


def q(sql: str, params: tuple | list = ()) -> list[dict]:
    cur = get_db().execute(sql, params)
    return [dict(r) for r in cur.fetchall()]


def q1(sql: str, params: tuple | list = ()):
    cur = get_db().execute(sql, params)
    row = cur.fetchone()
    return dict(row) if row else None


def ex(sql: str, params: tuple | list = ()) -> int:
    conn = get_db()
    cur = conn.execute(sql, params)
    conn.commit()
    return cur.lastrowid


def set_setting(key: str, value: str) -> None:
    ex("INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))


def get_setting(key: str, default: str = "") -> str:
    row = q1("SELECT value FROM settings WHERE key=?", (key,))
    return row["value"] if row else default


def init_db() -> None:
    conn = get_db()
    conn.executescript(SCHEMA)
    for table in LEGACY_TABLES:
        conn.execute(f"DROP TABLE IF EXISTS {table}")
    conn.commit()
    seeded = q1("SELECT value FROM settings WHERE key='seeded'")
    if not seeded:
        _seed(conn)
        conn.commit()


def _seed(conn: sqlite3.Connection) -> None:
    now = iso()
    # Persistent single local admin profile (no login, no sessions).
    if conn.execute("SELECT COUNT(*) c FROM users WHERE provider='local'").fetchone()["c"] == 0:
        conn.execute(
            "INSERT INTO users(name, email, avatar, whatsapp, provider, role, created_at, last_login_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            ("Local Trader", None, "", None, "local", "admin", now, now),
        )
    for s in seed_data.UNIVERSE:
        conn.execute(
            "INSERT OR IGNORE INTO universe(symbol, sector, base_price, adr_pct, active) VALUES(?,?,?,?,1)",
            (s.symbol, s.sector, s.base_price, s.adr_pct),
        )
    if conn.execute("SELECT COUNT(*) c FROM blog_posts").fetchone()["c"] == 0:
        for p in seed_data.BLOG_POSTS:
            conn.execute(
                "INSERT INTO blog_posts(slug, title, excerpt, body, tags, published_at, status) VALUES(?,?,?,?,?,?,'published')",
                (p["slug"], p["title"], p["excerpt"], p["body"].strip(), p["tags"], p["published_at"]),
            )
    if conn.execute("SELECT COUNT(*) c FROM videos").fetchone()["c"] == 0:
        for i, les in enumerate(seed_data.LESSONS):
            conn.execute(
                "INSERT INTO videos(title, description, duration, notes, url, sort) VALUES(?,?,?,?,?,?)",
                (les["title"], les["description"], les["duration"], les["notes"], les["url"], i),
            )
    conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('seeded', ?)", (now,))
