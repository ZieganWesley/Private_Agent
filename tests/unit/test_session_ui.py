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
