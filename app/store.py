"""Tiny JSON + SQLite persistence layer (stdlib only)."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from typing import Any

from . import paths

_lock = threading.RLock()
_local = threading.local()


# --------------------------------------------------------------------------- #
# JSON documents
# --------------------------------------------------------------------------- #
def read_json(path, default: Any = None) -> Any:
    with _lock:
        p = os.fspath(path)
        if not os.path.exists(p):
            return default
        try:
            with open(p, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            return default


def write_json(path, data: Any) -> None:
    with _lock:
        p = os.fspath(path)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
        os.replace(tmp, p)


def now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


# --------------------------------------------------------------------------- #
# SQLite
# --------------------------------------------------------------------------- #
SCHEMA = """
CREATE TABLE IF NOT EXISTS threads (
    id TEXT PRIMARY KEY,
    title TEXT,
    kind TEXT,
    created_at TEXT,
    updated_at TEXT
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    thread_id TEXT,
    agent_id TEXT,
    agent_name TEXT,
    role TEXT,
    content TEXT,
    model TEXT,
    provider TEXT,
    tokens INTEGER DEFAULT 0,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS actions (
    id TEXT PRIMARY KEY,
    type TEXT,
    platform TEXT,
    account_id TEXT,
    account_handle TEXT,
    agent_id TEXT,
    payload TEXT,
    status TEXT,
    risk TEXT,
    result TEXT,
    note TEXT,
    created_at TEXT,
    decided_at TEXT,
    executed_at TEXT
);
CREATE TABLE IF NOT EXISTS activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT,
    message TEXT,
    meta TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS memory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_id TEXT,
    key TEXT,
    value TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS schedules (
    id TEXT PRIMARY KEY,
    action_id TEXT,
    run_at TEXT,
    status TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS usage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    provider TEXT,
    model TEXT,
    tokens INTEGER,
    created_at TEXT
);
"""


def db() -> sqlite3.Connection:
    conn = getattr(_local, "conn", None)
    if conn is None:
        conn = sqlite3.connect(os.fspath(paths.DB_FILE), timeout=30, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)
        conn.commit()
        _local.conn = conn
    return conn


def q(sql: str, params: tuple = ()) -> list[dict]:
    with _lock:
        cur = db().execute(sql, params)
        rows = [dict(r) for r in cur.fetchall()]
        cur.close()
        return rows


def x(sql: str, params: tuple = ()) -> None:
    with _lock:
        conn = db()
        conn.execute(sql, params)
        conn.commit()


def log_activity(kind: str, message: str, meta: dict | None = None) -> None:
    x(
        "INSERT INTO activity (kind, message, meta, created_at) VALUES (?,?,?,?)",
        (kind, message, json.dumps(meta or {}, ensure_ascii=False), now()),
    )
    try:
        with open(os.fspath(paths.LOG_FILE), "a", encoding="utf-8") as fh:
            fh.write(f"[{now()}] {kind.upper()}: {message}\n")
    except Exception:
        pass
