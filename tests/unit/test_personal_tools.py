"""Tests for issue #119: permission-gated local personal todo tools."""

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
    create_personal_todo,
    delete_personal_todo,
    list_personal_todos,
    update_personal_todo,
)

_DROPPED_TOOL_NAMES = {
    "create_calendar_event",
    "list_calendar_events",
    "update_calendar_event",
    "delete_calendar_event",
    "draft_email",
    "list_email_drafts",
    "send_email",
}


@pytest.fixture
def session(tmp_path):
    set_tool_context(
        ToolContext(db_path=str(tmp_path / "memory.db"), session_id="session-1")
    )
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


def test_personal_tools_are_registered_and_permission_gated():
    names = {
        "create_personal_todo",
        "list_personal_todos",
        "update_personal_todo",
        "delete_personal_todo",
    }
    assert names <= set(AVAILABLE_TOOLS)
    assert not (_DROPPED_TOOL_NAMES & set(AVAILABLE_TOOLS))
    assert "Personal" in PACKS
    assert PACKS["Personal"].tools == names
    assert "Personal" in route_packs("add a todo for my dentist appointment")
    assert "Personal" not in route_packs("draft an email to Sam")
    assert "Personal" not in route_packs("book a calendar event")

    assert not (_DROPPED_TOOL_NAMES & NETWORK_TOOL_NAMES)
    assert "delete_personal_todo" in MUTATING_TOOL_NAMES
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
    assert "local" in catalog["create_personal_todo"]["permission"]
    assert "local" in catalog["list_personal_todos"]["permission"]


def test_permission_sets_only_name_registered_tools():
    import code_tasks
    from agent.permissions import MONITORED_COMMAND_TOOL_NAMES
    from tools import (
        LOCAL_MEDIA_TOOL_NAMES,
        PERSONAL_READ_TOOL_NAMES,
        PERSONAL_WRITE_TOOL_NAMES,
    )

    registered = set(AVAILABLE_TOOLS) | {
        code_tasks.run_project_unit_tests.name,
        "checkpoint_code_task",
        "finalize_code_task",
    }
    assert registered >= MUTATING_TOOL_NAMES
    assert registered >= MONITORED_COMMAND_TOOL_NAMES
    assert registered >= NETWORK_TOOL_NAMES
    assert registered >= LOCAL_MEDIA_TOOL_NAMES
    assert registered >= PERSONAL_READ_TOOL_NAMES
    assert registered >= PERSONAL_WRITE_TOOL_NAMES
