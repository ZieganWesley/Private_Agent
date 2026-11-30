"""Focused tests for SessionUI bindings used by the production chat ribbon."""

from __future__ import annotations

from io import StringIO

from rich.console import Console

from ui.chat_screen import ChatScreenUI
from ui.session_ui import SessionUI


def test_session_ui_binds_non_default_facts_to_chat_ribbon():
    console = Console(file=StringIO(), width=100, height=30, no_color=True)
    ui = SessionUI(console=console, status_bar=False)
    ui.bind(
        model="remote-model",
        permission="manual",
        provider="Online",
        thinking_enabled=True,
        thinking_effort="high",
        mode="research",
        tools_used=4,
        internet_online=False,
        internet_allowed=False,
        workspace_enabled=False,
        rag_enabled=False,
        skills_count=7,
        capabilities={"tools": "no", "function_calls": "yes"},
    )

    screen = ChatScreenUI(console, ui._current_state)
    screen.add_user("hello")
    # Render through the same path the runtime uses.
    output = StringIO()
    Console(file=output, width=100, no_color=True).print(screen.render())
    rendered = output.getvalue()

    for expected in (
        "Mode:research",
        "🧰Tools:4",
        "📴Net:block",
        "📁WS:off",
        "🔎RAG:off",
        "📚Skills:7",
        "Caps:🚫⚡",
    ):
        assert expected in rendered, expected


def _quiet_session() -> SessionUI:
    console = Console(file=StringIO(), width=100, height=30, no_color=True)
    return SessionUI(console=console, status_bar=False)


def test_session_close_is_idempotent_and_stops_the_chat_surface():
    from unittest.mock import MagicMock

    ui = _quiet_session()
    screen = MagicMock()
    ui.attach_screen(screen)

    ui.close()
    ui.close()

    assert ui.closed
    # One teardown per surface, however many exit paths report the close.
    screen.stop.assert_called_once()


def test_close_active_sessions_is_the_shutdown_safety_net():
    from ui.session_ui import close_active_sessions

    ui = _quiet_session()

    close_active_sessions()
    assert ui.closed

    # A second pass must not raise or reach the screen again.
    close_active_sessions()
    assert ui.closed


def test_a_screen_attached_after_close_is_stopped_immediately():
    from unittest.mock import MagicMock

    ui = _quiet_session()
    ui.close()
    late_screen = MagicMock()
    ui.attach_screen(late_screen)

    assert ui._screen is None
    late_screen.stop.assert_called_once()
