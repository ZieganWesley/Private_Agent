"""Personal productivity records: local todos.

Rows stay in local SQLite and are scoped to the session that created them, so
a resumed session can list what it saved.
"""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import threading
    from collections.abc import Callable
    from contextlib import AbstractContextManager
    from typing import Any

_TODO_COLUMNS = (
    "id",
    "session_id",
    "title",
    "notes",
    "due_date",
    "status",
    "created_at",
    "updated_at",
)


def _as_dict(columns: tuple[str, ...], row: tuple | None) -> dict | None:
    if row is None:
        return None
    return dict(zip(columns, row, strict=False))


def _rows(columns: tuple[str, ...], rows: list[tuple]) -> list[dict]:
    return [record for row in rows if (record := _as_dict(columns, row))]


class PersonalMixin:
    """Personal todos kept in local SQLite."""

    conn: sqlite3.Connection
    _lock: threading.Lock
    _write_transaction: Callable[[], AbstractContextManager[None]]

    def create_personal_todo(
        self,
        session_id: str,
        title: str,
        *,
        notes: str = "",
        due_date: str | None = None,
    ) -> dict:
        """Store one personal todo and return the saved row."""
        with self._lock, self._write_transaction():
            cursor = self.conn.execute(
                "INSERT INTO personal_todos (session_id, title, notes, due_date) "
                "VALUES (?, ?, ?, ?)",
                (session_id, title, notes, due_date),
            )
            row = self.conn.execute(
                f"SELECT {', '.join(_TODO_COLUMNS)} FROM personal_todos WHERE id = ?",  # nosec B608 - column names are fixed
                (cursor.lastrowid,),
            ).fetchone()
        todo = _as_dict(_TODO_COLUMNS, row)
        if todo is None:
            raise sqlite3.DatabaseError("Saved personal todo could not be read back.")
        return todo

    def list_personal_todos(
        self, session_id: str, *, status: str = "open", limit: int = 50
    ) -> list[dict]:
        """List this session's todos, oldest due date first."""
        where: str
        params: tuple[str, ...]
        if status == "all":
            where, params = "session_id = ?", (session_id,)
        else:
            where, params = "session_id = ? AND status = ?", (session_id, status)
        with self._lock:
            rows = self.conn.execute(
                f"SELECT {', '.join(_TODO_COLUMNS)} FROM personal_todos "  # nosec B608 - column names are fixed
                f"WHERE {where} ORDER BY (due_date IS NULL), due_date, id LIMIT ?",
                (*params, limit),
            ).fetchall()
        return _rows(_TODO_COLUMNS, rows)

    def update_personal_todo(
        self,
        session_id: str,
        todo_id: int,
        *,
        title: str | None = None,
        notes: str | None = None,
        due_date: str | None = None,
        status: str | None = None,
    ) -> dict | None:
        """Change the given fields of one todo; ``None`` means keep the value."""
        assignments = []
        values: list[Any] = []
        for column, value in (
            ("title", title),
            ("notes", notes),
            ("due_date", due_date),
            ("status", status),
        ):
            if value is not None:
                assignments.append(f"{column} = ?")
                values.append(value)
        if not assignments:
            raise ValueError("No todo field was given to update.")
        with self._lock, self._write_transaction():
            self.conn.execute(
                "UPDATE personal_todos SET "  # nosec B608 - column names are fixed; values are parameterized
                + ", ".join(assignments)
                + ", updated_at = CURRENT_TIMESTAMP WHERE id = ? AND session_id = ?",
                (*values, todo_id, session_id),
            )
            row = self.conn.execute(
                f"SELECT {', '.join(_TODO_COLUMNS)} FROM personal_todos "  # nosec B608 - column names are fixed
                "WHERE id = ? AND session_id = ?",
                (todo_id, session_id),
            ).fetchone()
        return _as_dict(_TODO_COLUMNS, row)

    def delete_personal_todo(self, session_id: str, todo_id: int) -> bool:
        with self._lock, self._write_transaction():
            cursor = self.conn.execute(
                "DELETE FROM personal_todos WHERE id = ? AND session_id = ?",
                (todo_id, session_id),
            )
        return cursor.rowcount > 0
