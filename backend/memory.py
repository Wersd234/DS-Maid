"""SQLite 记忆系统：短期消息窗口 + 长期记忆（M1 建表并支撑短期历史，长期提炼 M3 启用）。"""

from __future__ import annotations

import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Message:
    role: str
    content: str
    mood: str | None = None


@dataclass
class MemoryFact:
    fact: str
    category: str = "general"
    importance: int = 1


class Memory:
    """线程内串行访问 SQLite；调用方在异步上下文中用 asyncio.to_thread 包裹。"""

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    mood TEXT,
                    created_at REAL NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    fact TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'general',
                    importance INTEGER NOT NULL DEFAULT 1,
                    created_at REAL NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS todos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    text TEXT NOT NULL,
                    done INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    done_at REAL
                )
                """
            )
            conn.commit()

    def add_message(self, role: str, content: str, mood: str | None = None) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO messages (role, content, mood, created_at) VALUES (?, ?, ?, ?)",
                (role, content, mood, time.time()),
            )
            conn.commit()

    def load_recent(self, turns: int = 12) -> list[Message]:
        """返回最近 N 轮（每轮按一条 user + 一条 assistant，取上限 2N 条）。"""
        limit = max(1, turns) * 2
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT role, content, mood FROM messages ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [Message(role=r["role"], content=r["content"], mood=r["mood"]) for r in reversed(rows)]

    def save_memory_note(self, note: str, category: str = "general", importance: int = 1) -> None:
        note = (note or "").strip()
        if not note:
            return
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO memories (fact, category, importance, created_at) VALUES (?, ?, ?, ?)",
                (note, category, importance, time.time()),
            )
            conn.commit()

    def load_memories(self, limit: int = 15) -> list[MemoryFact]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT fact, category, importance FROM memories "
                "ORDER BY importance DESC, created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            MemoryFact(fact=r["fact"], category=r["category"], importance=r["importance"])
            for r in rows
        ]

    # ---- 待办（本地工具） ----
    def add_todo(self, text: str) -> int:
        text = (text or "").strip()[:200]
        if not text:
            raise ValueError("待办内容不能为空")
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO todos (text, done, created_at) VALUES (?, 0, ?)",
                (text, time.time()),
            )
            conn.commit()
            return int(cur.lastrowid)

    def list_todos(self, include_done: bool = False) -> list[dict]:
        sql = "SELECT id, text, done FROM todos"
        if not include_done:
            sql += " WHERE done = 0"
        sql += " ORDER BY done ASC, id ASC"
        with self._lock, self._connect() as conn:
            rows = conn.execute(sql).fetchall()
        return [{"id": r["id"], "text": r["text"], "done": bool(r["done"])} for r in rows]

    def complete_todo(self, todo_id: int) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE todos SET done = 1, done_at = ? WHERE id = ? AND done = 0",
                (time.time(), int(todo_id)),
            )
            conn.commit()
            return cur.rowcount > 0
