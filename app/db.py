import sqlite3
from contextlib import contextmanager

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT UNIQUE NOT NULL,
  password TEXT NOT NULL,
  gemini_key TEXT,
  youtube_token TEXT,
  youtube_channel TEXT,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS videos(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  topic TEXT NOT NULL,
  language TEXT NOT NULL,
  voice TEXT NOT NULL,
  style TEXT NOT NULL,
  seconds INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'queued',
  progress TEXT DEFAULT '',
  error TEXT DEFAULT '',
  title TEXT DEFAULT '',
  description TEXT DEFAULT '',
  tags TEXT DEFAULT '',
  privacy TEXT DEFAULT 'private',
  publish_at TEXT,
  made_for_kids INTEGER DEFAULT 0,
  youtube_id TEXT,
  uploaded_at TEXT,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
"""


@contextmanager
def connect():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.DATA_DIR / "app.db", timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init():
    with connect() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript(SCHEMA)


def one(sql, *args):
    with connect() as c:
        return c.execute(sql, args).fetchone()


def all_(sql, *args):
    with connect() as c:
        return c.execute(sql, args).fetchall()


def run(sql, *args):
    with connect() as c:
        cur = c.execute(sql, args)
        return cur.lastrowid if sql.lstrip().upper().startswith("INSERT") else cur.rowcount
