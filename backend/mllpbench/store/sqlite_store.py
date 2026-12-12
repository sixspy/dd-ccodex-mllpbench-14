"""SQLite 访问。"""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator


class SqliteStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn: sqlite3.Connection | None = None
        # 单连接多线程：所有写与「读-改-写」临界区都必须过这把可重入锁，
        # 否则并发爆深洪峰会把 commit 交织成 sqlite3.OperationalError。
        self._lock = threading.RLock()
        # 熔断闩锁的内存快照：爆深风暴下拒收热路径不必每次回表。
        self.breaker_memo: dict | None = None

    def connect(self) -> sqlite3.Connection:
        if self._conn is None:
            self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            # WAL + NORMAL：拒收风暴下不再每条都 fsync，单条拒收耗时才压得住。
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
        return self._conn

    @contextmanager
    def locked(self) -> Iterator[None]:
        """跨多条语句的临界区（如爆深闸门的查深度→落册/拒收）。"""
        self._lock.acquire()
        try:
            yield
        finally:
            self._lock.release()

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self.connect().execute(sql, params)
            self.connect().commit()
            return cur

    def fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> dict | None:
        with self._lock:
            row = self.connect().execute(sql, params).fetchone()
            return dict(row) if row else None

    def fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict]:
        with self._lock:
            rows = self.connect().execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None
