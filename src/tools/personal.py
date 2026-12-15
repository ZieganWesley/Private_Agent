"""Personal productivity tools: local todos, calendar events and email drafts.

Todos and events live only in local SQLite. Email drafts stay local too; the
``send_email`` tool is the only one that contacts a mail server, and it needs a
configured SMTP account.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import NamedTuple

from langchain_core.tools import tool

from database import PersistentMemory

from . import get_tool_context
from .schemas import (
    CreateCalendarEventInput,
    CreateEmailDraftInput,
    CreatePersonalTodoInput,
    DeleteCalendarEventInput,
    DeletePersonalTodoInput,
    ListCalendarEventsInput,
    ListEmailDraftsInput,
    ListPersonalTodosInput,
    SendEmailInput,
    UpdateCalendarEventInput,
    UpdatePersonalTodoInput,
)

_SMTP_HOST_ENV = "PRIVATE_AGENT_SMTP_HOST"
_SMTP_PORT_ENV = "PRIVATE_AGENT_SMTP_PORT"
_SMTP_FROM_ENV = "PRIVATE_AGENT_SMTP_FROM"
_SMTP_USER_ENV = "PRIVATE_AGENT_SMTP_USER"
_SMTP_PASSWORD_ENV = "PRIVATE_AGENT_SMTP_PASSWORD"
_SMTP_STARTTLS_ENV = "PRIVATE_AGENT_SMTP_STARTTLS"
_SMTP_TIMEOUT_SECONDS = 30
_NO_SESSION = "Error: Personal tools need an active session."
_STORAGE_ERRORS = (sqlite3.Error, ValueError, OSError)


class _SmtpSettings(NamedTuple):
    host: str
    port: int
    sender: str
    user: str
    password: str
    starttls: bool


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


def _comparable(value: str) -> datetime:
    """Return a naive datetime so a date and a date-time can be compared."""
    return datetime.fromisoformat(value).replace(tzinfo=None)


def _todo_line(todo: dict) -> str:
    due = f", due {todo['due_date']}" if todo["due_date"] else ""
    return f"#{todo['id']} [{todo['status']}] {todo['title']}{due}"


def _event_line(event: dict) -> str:
    location = f", at {event['location']}" if event["location"] else ""
    return (
        f"#{event['id']} {event['title']}: {event['starts_at']} to "
        f"{event['ends_at']}{location}"
    )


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


@tool(args_schema=CreateCalendarEventInput)
def create_calendar_event(
    title: str,
    starts_at: str,
    ends_at: str | None = None,
    location: str = "",
    notes: str = "",
) -> str:
    """Save a calendar event in local SQLite. One hour is the default length."""
    session_id = _session_id()
    if session_id is None:
        return _NO_SESSION
    title = title.strip()
    if not title:
        return "Error: The event title must not be empty."
    try:
        start = _iso(starts_at, "starts_at")
        if start is None:
            return "Error: starts_at is required."
        end = _iso(ends_at, "ends_at")
        if end is None:
            end = (datetime.fromisoformat(start) + timedelta(hours=1)).isoformat(
                timespec="minutes"
            )
        if _comparable(end) <= _comparable(start):
            return "Error: ends_at must be later than starts_at."
    except ValueError as exc:
        return f"Error: {exc}"
    try:
        with _personal_memory() as memory:
            event = memory.create_calendar_event(
                session_id,
                title,
                starts_at=start,
                ends_at=end,
                location=location.strip(),
                notes=notes.strip(),
            )
    except _STORAGE_ERRORS as exc:
        return f"Error saving the calendar event: {exc}"
    return (
        f"Saved calendar event {_event_line(event)}. "
        "It is stored in local SQLite, not in an external calendar."
    )


@tool(args_schema=ListCalendarEventsInput)
def list_calendar_events(
    start_date: str | None = None, end_date: str | None = None, limit: int = 50
) -> str:
    """List saved calendar events, optionally inside a date range."""
    session_id = _session_id()
    if session_id is None:
        return _NO_SESSION
    try:
        start = _iso(start_date, "start_date")
        end = _iso(end_date, "end_date")
    except ValueError as exc:
        return f"Error: {exc}"
    if start and end and _comparable(end) < _comparable(start):
        return "Error: end_date must not be earlier than start_date."
    try:
        with _personal_memory() as memory:
            events = memory.list_calendar_events(
                session_id, start_date=start, end_date=end, limit=limit
            )
    except _STORAGE_ERRORS as exc:
        return f"Error reading calendar events: {exc}"
    if not events:
        return "No saved calendar events match this session and date range."
    return "\n".join(_event_line(event) for event in events)


@tool(args_schema=UpdateCalendarEventInput)
def update_calendar_event(
    event_id: int,
    title: str | None = None,
    starts_at: str | None = None,
    ends_at: str | None = None,
    location: str | None = None,
    notes: str | None = None,
) -> str:
    """Edit one saved calendar event."""
    session_id = _session_id()
    if session_id is None:
        return _NO_SESSION
    if title is not None and not title.strip():
        return "Error: The event title must not be empty."
    try:
        start = _iso(starts_at, "starts_at")
        end = _iso(ends_at, "ends_at")
    except ValueError as exc:
        return f"Error: {exc}"
    try:
        with _personal_memory() as memory:
            event = memory.update_calendar_event(
                session_id,
                event_id,
                title=title.strip() if title is not None else None,
                starts_at=start,
                ends_at=end,
                location=location.strip() if location is not None else None,
                notes=notes.strip() if notes is not None else None,
            )
    except _STORAGE_ERRORS as exc:
        return f"Error updating the calendar event: {exc}"
    if event is None:
        return f"Error: No calendar event #{event_id} is saved for this session."
    if _comparable(event["ends_at"]) <= _comparable(event["starts_at"]):
        return (
            "Error: The change would make ends_at no later than starts_at. "
            "Give a later ends_at as well."
        )
    return f"Updated calendar event {_event_line(event)}."


@tool(args_schema=DeleteCalendarEventInput)
def delete_calendar_event(event_id: int) -> str:
    """Delete one saved calendar event."""
    session_id = _session_id()
    if session_id is None:
        return _NO_SESSION
    try:
        with _personal_memory() as memory:
            deleted = memory.delete_calendar_event(session_id, event_id)
    except _STORAGE_ERRORS as exc:
        return f"Error deleting the calendar event: {exc}"
    if not deleted:
        return f"Error: No calendar event #{event_id} is saved for this session."
    return f"Deleted calendar event #{event_id}."


def _valid_address(address: str) -> bool:
    text = address.strip()
    if " " in text or "\n" in text or text.count("@") != 1:
        return False
    local, domain = text.split("@")
    return bool(local and domain)


@tool(args_schema=CreateEmailDraftInput)
def draft_email(to: str, subject: str, body: str) -> str:
    """Save an email draft in local SQLite. This does not send the email."""
    session_id = _session_id()
    if session_id is None:
        return _NO_SESSION
    if not _valid_address(to):
        return f"Error: '{to}' is not a usable email address."
    subject = subject.strip()
    if not subject:
        return "Error: The email subject must not be empty."
    if not body.strip():
        return "Error: The email body must not be empty."
    try:
        with _personal_memory() as memory:
            draft = memory.create_email_draft(session_id, to.strip(), subject, body)
    except _STORAGE_ERRORS as exc:
        return f"Error saving the email draft: {exc}"
    return (
        f"Saved email draft #{draft['id']} for {draft['to_addr']} with subject "
        f"'{draft['subject']}'. It was not sent. Use send_email with draft_id "
        f"{draft['id']} when the user approves sending."
    )


@tool(args_schema=ListEmailDraftsInput)
def list_email_drafts(limit: int = 20) -> str:
    """List saved email drafts for this session."""
    session_id = _session_id()
    if session_id is None:
        return _NO_SESSION
    try:
        with _personal_memory() as memory:
            drafts = memory.list_email_drafts(session_id, limit=limit)
    except _STORAGE_ERRORS as exc:
        return f"Error reading email drafts: {exc}"
    if not drafts:
        return "No email drafts are saved for this session."
    return "\n".join(
        f"#{draft['id']} [{draft['status']}] to {draft['to_addr']}: {draft['subject']}"
        for draft in drafts
    )


def _smtp_settings() -> _SmtpSettings | None:
    """Read the SMTP account from the environment; never log the values."""
    host = os.environ.get(_SMTP_HOST_ENV, "").strip()
    sender = os.environ.get(_SMTP_FROM_ENV, "").strip()
    if not host or not sender:
        return None
    try:
        port = int(os.environ.get(_SMTP_PORT_ENV, "587").strip() or "587")
    except ValueError:
        return None
    starttls = os.environ.get(_SMTP_STARTTLS_ENV, "1").strip().lower() not in {
        "0",
        "false",
        "no",
    }
    return _SmtpSettings(
        host=host,
        port=port,
        sender=sender,
        user=os.environ.get(_SMTP_USER_ENV, "").strip(),
        password=os.environ.get(_SMTP_PASSWORD_ENV, ""),
        starttls=starttls,
    )


@tool(args_schema=SendEmailInput)
def send_email(draft_id: int) -> str:
    """Send a saved email draft through the configured SMTP account."""
    session_id = _session_id()
    if session_id is None:
        return _NO_SESSION
    try:
        with _personal_memory() as memory:
            draft = memory.get_email_draft(session_id, draft_id)
            if draft is None:
                return f"Error: No email draft #{draft_id} is saved for this session."
            if draft["status"] == "sent":
                return f"Email draft #{draft_id} was already sent."
            settings = _smtp_settings()
            if settings is None:
                return (
                    f"Email was not sent: no SMTP account is configured. Draft "
                    f"#{draft_id} is still saved. Set {_SMTP_HOST_ENV}, "
                    f"{_SMTP_PORT_ENV} and {_SMTP_FROM_ENV} (plus {_SMTP_USER_ENV} "
                    f"and {_SMTP_PASSWORD_ENV} if the server needs a login), then "
                    "try again."
                )
            import smtplib
            from email.message import EmailMessage

            message = EmailMessage()
            message["From"] = settings.sender
            message["To"] = draft["to_addr"]
            message["Subject"] = draft["subject"]
            message.set_content(draft["body"])
            try:
                with smtplib.SMTP(
                    settings.host,
                    settings.port,
                    timeout=_SMTP_TIMEOUT_SECONDS,
                ) as client:
                    client.ehlo()
                    if settings.starttls:
                        client.starttls()
                        client.ehlo()
                    if settings.user:
                        client.login(settings.user, settings.password)
                    client.send_message(message)
            except (OSError, smtplib.SMTPException) as exc:
                return (
                    f"Email was not sent: {type(exc).__name__}: {exc}. "
                    f"Draft #{draft_id} is still saved; check the SMTP settings "
                    "and try again."
                )
            memory.mark_email_draft_sent(session_id, draft_id)
            return f"Sent email draft #{draft_id} to {draft['to_addr']}."
    except _STORAGE_ERRORS as exc:
        return f"Error sending the email draft: {exc}"
