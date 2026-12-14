"""Focused tests for loading_state on the chat screen while a turn runs."""

from __future__ import annotations

import io

from rich.console import Console

from ui.chat_screen import ChatScreenUI


def _render(renderable, width: int = 100) -> str:
    buffer = io.StringIO()
    Console(file=buffer, width=width, no_color=True).print(renderable)
    return buffer.getvalue()


def test_chat_screen_empty_transcript_while_processing_renders_loading_state():
    console = Console(file=io.StringIO(), width=100, height=30, no_color=True)
    screen = ChatScreenUI(console)
    screen.set_processing(True)
    rendered = _render(screen.render())
    assert "Loading" in rendered
    assert "Loading response" in rendered


def test_chat_screen_empty_transcript_idle_still_renders_empty_state():
    console = Console(file=io.StringIO(), width=100, height=30, no_color=True)
    screen = ChatScreenUI(console)
    rendered = _render(screen.render())
    assert "No messages yet." in rendered
