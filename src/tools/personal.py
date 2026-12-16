"""Personal productivity tools: local todos.

Todos live only in local SQLite and are scoped to the session that saved them.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime

from langchain_core.tools import tool

from database import PersistentMemory

from . import get_tool_context
from .schemas import (
    CreatePersonalTodoInput,
    DeletePersonalTodoInput,
    ListPersonalTodosInput,
    UpdatePersonalTodoInput,
)

_NO_SESSION = "Error: Personal tools need an active session."
_STORAGE_ERRORS = (sqlite3.Error, ValueError, OSError)


def _session_id() -> str | None:
    return get_tool_context().session_id


@contextmanager
def _personal_memory():
    """Open the session database for one tool call and always close it."""
    db_path = get_tool_context().db_path
    if not db_path:
        raise ValueError("Personal database is not configured for this session.")
    memory = PersistentMemory(db_path)
    try:
        yield memory
    finally:
        memory.close()


def _iso(value: str | None, field: str) -> str | None:
    """Validate one ISO 8601 date or date-time and return it in minute form."""
    text = (value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(
            f"{field} must be an ISO 8601 date or date-time, for example "
            "2026-12-20 or 2026-12-20T09:00."
        ) from exc
    return parsed.isoformat(timespec="minutes")


def _todo_line(todo: dict) -> str:
    due = f", due {todo['due_date']}" if todo["due_date"] else ""
    return f"#{todo['id']} [{todo['status']}] {todo['title']}{due}"


@tool(args_schema=CreatePersonalTodoInput)
def create_personal_todo(
    title: str, due_date: str | None = None, notes: str = ""
) -> str:
    """Save a personal todo in local SQLite. It is not shared with any account."""
    session_id = _session_id()
    if session_id is None:
        return _NO_SESSION
    title = title.strip()
    if not title:
        return "Error: The todo title must not be empty."
    try:
        due = _iso(due_date, "due_date")
    except ValueError as exc:
        return f"Error: {exc}"
    try:
        with _personal_memory() as memory:
            todo = memory.create_personal_todo(
                session_id, title, notes=notes.strip(), due_date=due
            )
    except _STORAGE_ERRORS as exc:
        return f"Error saving the personal todo: {exc}"
    return f"Saved personal todo {_todo_line(todo)}. It is stored in local SQLite."


@tool(args_schema=ListPersonalTodosInput)
def list_personal_todos(status: str = "open", limit: int = 50) -> str:
    """List the saved personal todos for this session."""
    session_id = _session_id()
    if session_id is None:
        return _NO_SESSION
    try:
        with _personal_memory() as memory:
            todos = memory.list_personal_todos(session_id, status=status, limit=limit)
    except _STORAGE_ERRORS as exc:
        return f"Error reading personal todos: {exc}"
    if not todos:
        return f"No personal todos with status '{status}' are saved for this session."
    return "\n".join(_todo_line(todo) for todo in todos)


@tool(args_schema=UpdatePersonalTodoInput)
def update_personal_todo(
    todo_id: int,
    title: str | None = None,
    due_date: str | None = None,
    notes: str | None = None,
    status: str | None = None,
) -> str:
    """Edit a personal todo or mark it done or open again."""
    session_id = _session_id()
    if session_id is None:
        return _NO_SESSION
    if title is not None and not title.strip():
        return "Error: The todo title must not be empty."
    try:
        due = _iso(due_date, "due_date")
    except ValueError as exc:
        return f"Error: {exc}"
    try:
        with _personal_memory() as memory:
            todo = memory.update_personal_todo(
                session_id,
                todo_id,
                title=title.strip() if title is not None else None,
                notes=notes.strip() if notes is not None else None,
                due_date=due,
                status=status,
            )
    except _STORAGE_ERRORS as exc:
        return f"Error updating the personal todo: {exc}"
    if todo is None:
        return f"Error: No personal todo #{todo_id} is saved for this session."
    return f"Updated personal todo {_todo_line(todo)}."


@tool(args_schema=DeletePersonalTodoInput)
def delete_personal_todo(todo_id: int) -> str:
    """Delete one personal todo from local SQLite."""
    session_id = _session_id()
    if session_id is None:
        return _NO_SESSION
    try:
        with _personal_memory() as memory:
            deleted = memory.delete_personal_todo(session_id, todo_id)
    except _STORAGE_ERRORS as exc:
        return f"Error deleting the personal todo: {exc}"
    if not deleted:
        return f"Error: No personal todo #{todo_id} is saved for this session."
    return f"Deleted personal todo #{todo_id}."
