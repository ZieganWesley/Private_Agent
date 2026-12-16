"""Persisted record of executed tool calls."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import sqlite3
    import threading
    from collections.abc import Callable
    from contextlib import AbstractContextManager


class ToolCallMixin:
    """Store bounded tool-call summaries for audit and follow-up turns."""

    conn: sqlite3.Connection
    _lock: threading.Lock
    _write_transaction: Callable[[], AbstractContextManager[None]]

    def save_tool_call(
        self,
        session_id: str,
        turn_id: str | None,
        tool_name: str,
        arguments: str,
        result: str,
        *,
        ok: bool = True,
        status: str | None = None,
    ) -> int:
        """Store one executed tool call and return its row id."""
        if status is None:
            status = "ok" if ok else "error"
        elif status not in {"ok", "error", "denied", "blocked"}:
            status = "error"
        with self._lock, self._write_transaction():
            cursor = self.conn.execute(
                "INSERT INTO tool_calls "
                "(session_id, turn_id, tool_name, arguments, result, status) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    session_id,
                    turn_id,
                    tool_name,
                    arguments,
                    result,
                    status,
                ),
            )
            return int(cursor.lastrowid or 0)

    def get_tool_calls(
        self,
        session_id: str,
        limit: int = 50,
    ) -> list[dict]:
        """Return saved tool calls for one session, newest first."""
        if not session_id:
            return []
        limit = max(1, min(int(limit), 500))
        with self._lock:
            rows = self.conn.execute(
                "SELECT id, turn_id, tool_name, arguments, result, status, timestamp "
                "FROM tool_calls WHERE session_id = ? ORDER BY id DESC LIMIT ?",
                (session_id, limit),
            ).fetchall()
        return [
            {
                "id": int(row[0]),
                "turn_id": row[1],
                "tool_name": row[2],
                "arguments": row[3],
                "result": row[4],
                "status": row[5],
                "timestamp": row[6],
            }
            for row in rows
        ]
