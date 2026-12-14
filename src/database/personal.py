"""Personal productivity records: todos, calendar events and email drafts.

Rows stay in local SQLite and are scoped to the session that created them, so
a resumed session can list what it saved. Email drafts are stored here; the
send tool is the only part that may leave the machine.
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
_EVENT_COLUMNS = (
    "id",
    "session_id",
    "title",
    "starts_at",
    "ends_at",
    "location",
    "notes",
    "created_at",
    "updated_at",
)
_DRAFT_COLUMNS = (
    "id",
    "session_id",
    "to_addr",
    "subject",
    "body",
    "status",
    "created_at",
    "updated_at",
)


def _as_dict(columns: tuple[str, ...], row: tuple | None) -> dict | None:
    if row is None:
        return None
    return dict(zip(columns, row, strict=False))


class PersonalMixin:
    """Personal todos, calendar events and email drafts."""

    conn: sqlite3.Connection
    _lock: threading.Lock
    _write_transaction: Callable[[], AbstractContextManager[None]]

    def _ensure_personal_tables(self) -> None:
        with self._lock, self._write_transaction():
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS personal_todos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    notes TEXT NOT NULL DEFAULT '',
                    due_date TEXT,
                    status TEXT NOT NULL DEFAULT 'open'
                        CHECK (status IN ('open', 'done')),
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_personal_todos_session "
                "ON personal_todos(session_id, status, id)"
            )
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS personal_calendar_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    starts_at TEXT NOT NULL,
                    ends_at TEXT NOT NULL,
                    location TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_personal_events_session "
                "ON personal_calendar_events(session_id, starts_at, id)"
            )
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS personal_email_drafts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    to_addr TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    body TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'draft'
                        CHECK (status IN ('draft', 'sent')),
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_personal_drafts_session "
                "ON personal_email_drafts(session_id, id)"
            )

    def _select_personal(
        self, table: str, columns: tuple[str, ...], where: str, params: tuple
    ) -> list[dict]:
        rows = self.conn.execute(
            f"SELECT {', '.join(columns)} FROM {table} WHERE {where}", params
        ).fetchall()
        return [record for row in rows if (record := _as_dict(columns, row))]

    def create_personal_todo(
        self,
        session_id: str,
        title: str,
        *,
        notes: str = "",
        due_date: str | None = None,
    ) -> dict:
        """Store one personal todo and return the saved row."""
        self._ensure_personal_tables()
        with self._lock, self._write_transaction():
            cursor = self.conn.execute(
                "INSERT INTO personal_todos (session_id, title, notes, due_date) "
                "VALUES (?, ?, ?, ?)",
                (session_id, title, notes, due_date),
            )
            row = self.conn.execute(
                f"SELECT {', '.join(_TODO_COLUMNS)} FROM personal_todos WHERE id = ?",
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
        self._ensure_personal_tables()
        params: tuple[Any, ...]
        if status == "all":
            where, params = "session_id = ?", (session_id,)
        else:
            where, params = "session_id = ? AND status = ?", (session_id, status)
        with self._lock:
            rows = self.conn.execute(
                "SELECT "
                + ", ".join(_TODO_COLUMNS)
                + " FROM personal_todos WHERE "
                + where
                + " ORDER BY (due_date IS NULL), due_date, id LIMIT ?",
                (*params, limit),
            ).fetchall()
        return [record for row in rows if (record := _as_dict(_TODO_COLUMNS, row))]

    def get_personal_todo(self, session_id: str, todo_id: int) -> dict | None:
        self._ensure_personal_tables()
        with self._lock:
            row = self.conn.execute(
                "SELECT "
                + ", ".join(_TODO_COLUMNS)
                + " FROM personal_todos WHERE id = ? AND session_id = ?",
                (todo_id, session_id),
            ).fetchone()
        return _as_dict(_TODO_COLUMNS, row)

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
        self._ensure_personal_tables()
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
                "UPDATE personal_todos SET "
                + ", ".join(assignments)
                + ", updated_at = CURRENT_TIMESTAMP WHERE id = ? AND session_id = ?",
                (*values, todo_id, session_id),
            )
            row = self.conn.execute(
                "SELECT "
                + ", ".join(_TODO_COLUMNS)
                + " FROM personal_todos WHERE id = ? AND session_id = ?",
                (todo_id, session_id),
            ).fetchone()
        return _as_dict(_TODO_COLUMNS, row)

    def delete_personal_todo(self, session_id: str, todo_id: int) -> bool:
        self._ensure_personal_tables()
        with self._lock, self._write_transaction():
            cursor = self.conn.execute(
                "DELETE FROM personal_todos WHERE id = ? AND session_id = ?",
                (todo_id, session_id),
            )
        return cursor.rowcount > 0

    def create_calendar_event(
        self,
        session_id: str,
        title: str,
        *,
        starts_at: str,
        ends_at: str,
        location: str = "",
        notes: str = "",
    ) -> dict:
        self._ensure_personal_tables()
        with self._lock, self._write_transaction():
            cursor = self.conn.execute(
                "INSERT INTO personal_calendar_events "
                "(session_id, title, starts_at, ends_at, location, notes) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (session_id, title, starts_at, ends_at, location, notes),
            )
            row = self.conn.execute(
                "SELECT "
                + ", ".join(_EVENT_COLUMNS)
                + " FROM personal_calendar_events WHERE id = ?",
                (cursor.lastrowid,),
            ).fetchone()
        event = _as_dict(_EVENT_COLUMNS, row)
        if event is None:
            raise sqlite3.DatabaseError("Saved calendar event could not be read back.")
        return event

    def list_calendar_events(
        self,
        session_id: str,
        *,
        start_date: str | None = None,
        end_date: str | None = None,
        limit: int = 50,
    ) -> list[dict]:
        """List this session's events that overlap the given bounds."""
        self._ensure_personal_tables()
        conditions = ["session_id = ?"]
        params: list[Any] = [session_id]
        if start_date is not None:
            conditions.append("ends_at >= ?")
            params.append(start_date)
        if end_date is not None:
            conditions.append("starts_at <= ?")
            params.append(end_date)
        with self._lock:
            rows = self.conn.execute(
                "SELECT "
                + ", ".join(_EVENT_COLUMNS)
                + " FROM personal_calendar_events WHERE "
                + " AND ".join(conditions)
                + " ORDER BY starts_at, id LIMIT ?",
                (*params, limit),
            ).fetchall()
        return [record for row in rows if (record := _as_dict(_EVENT_COLUMNS, row))]

    def get_calendar_event(self, session_id: str, event_id: int) -> dict | None:
        self._ensure_personal_tables()
        with self._lock:
            row = self.conn.execute(
                "SELECT "
                + ", ".join(_EVENT_COLUMNS)
                + " FROM personal_calendar_events WHERE id = ? AND session_id = ?",
                (event_id, session_id),
            ).fetchone()
        return _as_dict(_EVENT_COLUMNS, row)

    def update_calendar_event(
        self,
        session_id: str,
        event_id: int,
        *,
        title: str | None = None,
        starts_at: str | None = None,
        ends_at: str | None = None,
        location: str | None = None,
        notes: str | None = None,
    ) -> dict | None:
        self._ensure_personal_tables()
        assignments = []
        values: list[Any] = []
        for column, value in (
            ("title", title),
            ("starts_at", starts_at),
            ("ends_at", ends_at),
            ("location", location),
            ("notes", notes),
        ):
            if value is not None:
                assignments.append(f"{column} = ?")
                values.append(value)
        if not assignments:
            raise ValueError("No event field was given to update.")
        with self._lock, self._write_transaction():
            self.conn.execute(
                "UPDATE personal_calendar_events SET "
                + ", ".join(assignments)
                + ", updated_at = CURRENT_TIMESTAMP WHERE id = ? AND session_id = ?",
                (*values, event_id, session_id),
            )
            row = self.conn.execute(
                "SELECT "
                + ", ".join(_EVENT_COLUMNS)
                + " FROM personal_calendar_events WHERE id = ? AND session_id = ?",
                (event_id, session_id),
            ).fetchone()
        return _as_dict(_EVENT_COLUMNS, row)

    def delete_calendar_event(self, session_id: str, event_id: int) -> bool:
        self._ensure_personal_tables()
        with self._lock, self._write_transaction():
            cursor = self.conn.execute(
                "DELETE FROM personal_calendar_events WHERE id = ? AND session_id = ?",
                (event_id, session_id),
            )
        return cursor.rowcount > 0

    def create_email_draft(
        self,
        session_id: str,
        to_addr: str,
        subject: str,
        body: str,
    ) -> dict:
        self._ensure_personal_tables()
        with self._lock, self._write_transaction():
            cursor = self.conn.execute(
                "INSERT INTO personal_email_drafts "
                "(session_id, to_addr, subject, body) VALUES (?, ?, ?, ?)",
                (session_id, to_addr, subject, body),
            )
            row = self.conn.execute(
                "SELECT "
                + ", ".join(_DRAFT_COLUMNS)
                + " FROM personal_email_drafts WHERE id = ?",
                (cursor.lastrowid,),
            ).fetchone()
        draft = _as_dict(_DRAFT_COLUMNS, row)
        if draft is None:
            raise sqlite3.DatabaseError("Saved email draft could not be read back.")
        return draft

    def list_email_drafts(self, session_id: str, *, limit: int = 20) -> list[dict]:
        self._ensure_personal_tables()
        with self._lock:
            rows = self.conn.execute(
                "SELECT "
                + ", ".join(_DRAFT_COLUMNS)
                + " FROM personal_email_drafts WHERE session_id = ? "
                "ORDER BY id DESC LIMIT ?",
                (session_id, limit),
            ).fetchall()
        return [record for row in rows if (record := _as_dict(_DRAFT_COLUMNS, row))]

    def get_email_draft(self, session_id: str, draft_id: int) -> dict | None:
        self._ensure_personal_tables()
        with self._lock:
            row = self.conn.execute(
                "SELECT "
                + ", ".join(_DRAFT_COLUMNS)
                + " FROM personal_email_drafts WHERE id = ? AND session_id = ?",
                (draft_id, session_id),
            ).fetchone()
        return _as_dict(_DRAFT_COLUMNS, row)

    def mark_email_draft_sent(self, session_id: str, draft_id: int) -> bool:
        self._ensure_personal_tables()
        with self._lock, self._write_transaction():
            cursor = self.conn.execute(
                "UPDATE personal_email_drafts SET status = 'sent', "
                "updated_at = CURRENT_TIMESTAMP "
                "WHERE id = ? AND session_id = ? AND status = 'draft'",
                (draft_id, session_id),
            )
        return cursor.rowcount > 0
