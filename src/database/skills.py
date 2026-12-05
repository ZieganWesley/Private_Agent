"""Registered skill-file bookkeeping."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import sqlite3
    import threading
    from collections.abc import Callable
    from contextlib import AbstractContextManager
    from typing import Any

from config import (
    DEFAULT_EPISODIC_SUMMARIES,
)


class SkillMixin:
    """Registered skill-file bookkeeping."""

    conn: sqlite3.Connection
    _lock: threading.Lock
    _episode_fts_enabled: bool
    SCHEMA_TABLE_ALLOWLIST: Any
    _decode_episode_plan: Callable[..., Any]  # type: ignore[no-redef, attr-defined]
    _decode_resume_capsule: Callable[..., Any]  # type: ignore[no-redef, attr-defined]
    _decode_task_plan: Callable[..., Any]  # type: ignore[no-redef, attr-defined]
    _record_task_event: Callable[..., Any]  # type: ignore[no-redef, attr-defined]
    _refresh_task_resume_capsule: Callable[..., Any]  # type: ignore[no-redef, attr-defined]
    _sanitize_episode_text: Callable[..., Any]  # type: ignore[no-redef, attr-defined]
    _write_transaction: Callable[[], AbstractContextManager[None]]

    def register_skill_file(
        self,
        session_id: str,
        skill_file_path: str,
        description: str,
        *,
        source_task_id: str | None = None,
    ) -> int:
        """Associate a successfully created skill artifact with its originating session."""
        with self._lock, self.conn:
            cursor = self.conn.execute(
                "INSERT INTO chat_history "
                "(session_id, role, content, is_skill_file, skill_file_path, "
                "skill_task_id) VALUES (?, 'skill', ?, ?, ?, ?)",
                (
                    session_id,
                    description,
                    True,
                    skill_file_path,
                    source_task_id,
                ),
            )
            row_id = cursor.lastrowid
            if row_id is None:
                raise RuntimeError("SQLite did not report a row id for the insert")
            return int(row_id)

    def get_recent_skill_files(
        self,
        limit: int = DEFAULT_EPISODIC_SUMMARIES,
    ) -> list[dict[str, object]]:
        """Return recently registered skill artifacts and their source session."""
        with self._lock:
            rows = self.conn.execute(
                "SELECT id, session_id, timestamp, content, skill_file_path "
                "FROM chat_history WHERE is_skill_file = 1 "
                "ORDER BY id DESC LIMIT ?",
                (max(0, limit),),
            ).fetchall()
        return [
            {
                "id": row[0],
                "session_id": row[1],
                "timestamp": row[2],
                "description": row[3],
                "path": row[4],
            }
            for row in rows
        ]

    def count_registered_skill_files(self) -> int:
        with self._lock:
            row = self.conn.execute(
                "SELECT COUNT(*) FROM chat_history WHERE is_skill_file = 1"
            ).fetchone()
        return int(row[0])
