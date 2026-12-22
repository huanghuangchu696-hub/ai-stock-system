"""SQLite 缓存：减少对公开数据源的请求，并在数据源失败时回退到旧数据。"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional

from backend.utils.http import DataSourceError

DB_PATH = Path(__file__).resolve().parent / "cache.db"
_lock = threading.Lock()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS cache ("
        "key TEXT PRIMARY KEY, value TEXT NOT NULL, fetched_at REAL NOT NULL)"
    )
    return conn


def cache_get(key: str) -> Optional[tuple[Any, float]]:
    with _lock:
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT value, fetched_at FROM cache WHERE key = ?", (key,)
            ).fetchone()
        finally:
            conn.close()
    if row is None:
        return None
    return json.loads(row[0]), row[1]


def cache_set(key: str, value: Any) -> float:
    now = time.time()
    with _lock:
        conn = _connect()
        try:
            conn.execute(
                "INSERT INTO cache(key, value, fetched_at) VALUES(?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, fetched_at=excluded.fetched_at",
                (key, json.dumps(value, ensure_ascii=False), now),
            )
            conn.commit()
        finally:
            conn.close()
    return now


def cached(key: str, ttl_seconds: float, fetch: Callable[[], Any]) -> dict:
    """返回 {"data", "fetched_at", "stale", "warning"}。

    - 缓存未过期：直接返回缓存。
    - 已过期或没有缓存：调用 fetch；成功则写入缓存。
    - fetch 失败但有旧缓存：返回旧缓存并标记 stale=True、给出原因。
    - fetch 失败且没有缓存：把 DataSourceError 抛给上层。
    """
    hit = cache_get(key)
    now = time.time()
    if hit is not None and now - hit[1] < ttl_seconds:
        return {"data": hit[0], "fetched_at": hit[1], "stale": False, "warning": None}
    try:
        data = fetch()
    except DataSourceError as exc:
        if hit is not None:
            return {
                "data": hit[0],
                "fetched_at": hit[1],
                "stale": True,
                "warning": f"{exc}；当前显示的是之前缓存的数据",
            }
        raise
    fetched_at = cache_set(key, data)
    return {"data": data, "fetched_at": fetched_at, "stale": False, "warning": None}
