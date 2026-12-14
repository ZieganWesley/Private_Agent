"""Tests for issue #119: permission-gated personal todo, calendar and email tools."""

import smtplib

import pytest

from agent.capabilities import PACKS, route_packs
from agent.permissions import (
    MUTATING_TOOL_NAMES,
    tool_needs_permission,
)
from tools import (
    AVAILABLE_TOOLS,
    NETWORK_TOOL_NAMES,
    ToolContext,
    describe_tool_catalog,
    set_tool_context,
)
from tools.personal import (
    create_calendar_event,
    create_personal_todo,
    delete_calendar_event,
    delete_personal_todo,
    draft_email,
    list_calendar_events,
    list_email_drafts,
    list_personal_todos,
    send_email,
    update_calendar_event,
    update_personal_todo,
)

_SMTP_ENV = (
    "PRIVATE_AGENT_SMTP_HOST",
    "PRIVATE_AGENT_SMTP_PORT",
    "PRIVATE_AGENT_SMTP_FROM",
    "PRIVATE_AGENT_SMTP_USER",
    "PRIVATE_AGENT_SMTP_PASSWORD",
    "PRIVATE_AGENT_SMTP_STARTTLS",
)


class _FakeSMTP:
    sent: list = []

    def __init__(self, host, port, timeout=None):
        self.host = host
        self.port = port

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False

    def ehlo(self):
        return None

    def starttls(self):
        return None

    def login(self, user, password):
        self.user = user

    def send_message(self, message):
        _FakeSMTP.sent.append(message)


@pytest.fixture
def session(tmp_path, monkeypatch):
    set_tool_context(
        ToolContext(db_path=str(tmp_path / "memory.db"), session_id="session-1")
    )
    for name in _SMTP_ENV:
        monkeypatch.delenv(name, raising=False)
    _FakeSMTP.sent = []
    return tmp_path


def test_personal_todo_lifecycle_persists_in_sqlite(session):
    created = create_personal_todo.invoke(
        {"title": "Buy milk", "due_date": "2026-12-20", "notes": "two litres"}
    )

    assert "Saved personal todo #1" in created
    assert "local SQLite" in created
    listing = list_personal_todos.invoke({})
    assert "#1 [open] Buy milk, due 2026-12-20" in listing

    updated = update_personal_todo.invoke({"todo_id": 1, "status": "done"})
    assert "#1 [done] Buy milk" in updated
    assert "No personal todos with status 'open'" in list_personal_todos.invoke({})
    assert "#1 [done] Buy milk" in list_personal_todos.invoke({"status": "done"})

    assert "Deleted personal todo #1" in delete_personal_todo.invoke({"todo_id": 1})
    assert "No personal todos with status 'all'" in list_personal_todos.invoke(
        {"status": "all"}
    )


def test_personal_todo_rejects_bad_dates_and_unknown_ids(session):
    assert "Error: due_date must be an ISO 8601" in create_personal_todo.invoke(
        {"title": "Call back", "due_date": "next friday"}
    )
    assert "Error: No personal todo #9" in update_personal_todo.invoke(
        {"todo_id": 9, "status": "done"}
    )
    assert "Error: No personal todo #9" in delete_personal_todo.invoke({"todo_id": 9})


def test_personal_records_are_scoped_to_their_session(session):
    create_personal_todo.invoke({"title": "For session one"})
    set_tool_context(
        ToolContext(db_path=str(session / "memory.db"), session_id="session-2")
    )

    other = list_personal_todos.invoke({"status": "all"})
    assert "For session one" not in other
    assert "Error: No personal todo #1" in delete_personal_todo.invoke({"todo_id": 1})


def test_calendar_event_lifecycle_and_validation(session):
    created = create_calendar_event.invoke(
        {
            "title": "Standup",
            "starts_at": "2026-12-21T09:00",
            "location": "Room 2",
        }
    )

    assert (
        "Saved calendar event #1 Standup: 2026-12-21T09:00 to 2026-12-21T10:00"
        in created
    )
    assert "Room 2" in created
    assert "#1 Standup" in list_calendar_events.invoke(
        {"start_date": "2026-12-21", "end_date": "2026-12-22"}
    )
    assert "No saved calendar events" in list_calendar_events.invoke(
        {"start_date": "2027-01-01"}
    )

    updated = update_calendar_event.invoke(
        {"event_id": 1, "title": "Daily standup", "ends_at": "2026-12-21T09:15"}
    )
    assert "#1 Daily standup" in updated
    assert (
        "Error: ends_at must be later than starts_at."
        in create_calendar_event.invoke(
            {
                "title": "Backwards",
                "starts_at": "2026-12-21T10:00",
                "ends_at": "2026-12-21T09:00",
            }
        )
    )
    assert "Deleted calendar event #1" in delete_calendar_event.invoke({"event_id": 1})
    assert "Error: No calendar event #1" in delete_calendar_event.invoke(
        {"event_id": 1}
    )


def test_email_draft_is_local_and_send_needs_configuration(session):
    assert (
        "Error: 'not-an-address' is not a usable email address."
        in draft_email.invoke(
            {"to": "not-an-address", "subject": "Hi", "body": "There"}
        )
    )

    drafted = draft_email.invoke(
        {"to": "friend@example.com", "subject": "Lunch", "body": "See you at noon."}
    )
    assert "Saved email draft #1" in drafted
    assert "It was not sent." in drafted
    assert "#1 [draft] to friend@example.com: Lunch" in list_email_drafts.invoke({})

    failed = send_email.invoke({"draft_id": 1})
    assert "Email was not sent: no SMTP account is configured." in failed
    assert "PRIVATE_AGENT_SMTP_HOST" in failed
    # The draft survives a failed send so the user can fix the settings.
    assert "#1 [draft] to friend@example.com: Lunch" in list_email_drafts.invoke({})


def test_send_email_uses_smtp_and_marks_the_draft_sent(session, monkeypatch):
    draft_email.invoke(
        {"to": "friend@example.com", "subject": "Lunch", "body": "See you at noon."}
    )
    monkeypatch.setenv("PRIVATE_AGENT_SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("PRIVATE_AGENT_SMTP_PORT", "587")
    monkeypatch.setenv("PRIVATE_AGENT_SMTP_FROM", "me@example.com")
    monkeypatch.setenv("PRIVATE_AGENT_SMTP_USER", "me@example.com")
    monkeypatch.setenv("PRIVATE_AGENT_SMTP_PASSWORD", "secret")
    monkeypatch.setattr(smtplib, "SMTP", _FakeSMTP)

    sent = send_email.invoke({"draft_id": 1})

    assert sent == "Sent email draft #1 to friend@example.com."
    assert len(_FakeSMTP.sent) == 1
    message = _FakeSMTP.sent[0]
    assert message["To"] == "friend@example.com"
    assert message["Subject"] == "Lunch"
    assert "#1 [sent] to friend@example.com: Lunch" in list_email_drafts.invoke({})
    assert "already sent" in send_email.invoke({"draft_id": 1})


def test_send_email_reports_smtp_failure_without_losing_the_draft(session, monkeypatch):
    draft_email.invoke({"to": "friend@example.com", "subject": "Hi", "body": "There"})
    monkeypatch.setenv("PRIVATE_AGENT_SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("PRIVATE_AGENT_SMTP_FROM", "me@example.com")

    class _BrokenSMTP:
        def __init__(self, *args, **kwargs):
            raise OSError("connection refused")

    monkeypatch.setattr(smtplib, "SMTP", _BrokenSMTP)
    failed = send_email.invoke({"draft_id": 1})

    assert "Email was not sent: OSError: connection refused." in failed
    assert "Draft #1 is still saved" in failed
    assert "#1 [draft] to friend@example.com: Hi" in list_email_drafts.invoke({})


def test_personal_tools_are_registered_and_permission_gated():
    names = {
        "create_personal_todo",
        "list_personal_todos",
        "update_personal_todo",
        "delete_personal_todo",
        "create_calendar_event",
        "list_calendar_events",
        "update_calendar_event",
        "delete_calendar_event",
        "draft_email",
        "list_email_drafts",
        "send_email",
    }
    assert names <= set(AVAILABLE_TOOLS)
    assert "Personal" in PACKS
    assert names <= set(PACKS["Personal"].tools)
    assert "Personal" in route_packs("add a todo for my dentist appointment")
    assert "Personal" in route_packs("draft an email to Sam")

    assert "send_email" in NETWORK_TOOL_NAMES
    assert {"send_email", "delete_personal_todo", "delete_calendar_event"} <= (
        MUTATING_TOOL_NAMES
    )
    for name in names:
        assert tool_needs_permission(
            name,
            "auto",
            network_authorized=False,
            network_tool_names=NETWORK_TOOL_NAMES,
            mcp_tool_names=set(),
            mcp_auto_approve_tools=set(),
        ) == (name in MUTATING_TOOL_NAMES)

    catalog = {item["name"]: item for item in describe_tool_catalog()}
    assert "network consent" in catalog["send_email"]["permission"]
    assert "approval" in catalog["send_email"]["permission"]
    assert "local" in catalog["create_personal_todo"]["permission"]
