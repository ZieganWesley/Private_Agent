"""Focused tests for state helpers on chat transcript surfaces."""

from __future__ import annotations

import io

from rich.console import Console

from ui import empty_state
from ui.chat_screen import ChatScreenUI
from ui.chat_ui import ChatTranscript
from ui.state import StatusState


def _render(renderable, width: int = 100) -> str:
    buffer = io.StringIO()
    Console(file=buffer, width=width, no_color=True).print(renderable)
    return buffer.getvalue()


def test_chat_screen_empty_transcript_renders_empty_state():
    console = Console(file=io.StringIO(), width=100, height=30, no_color=True)
    screen = ChatScreenUI(console)
    rendered = _render(screen.render())
    assert "No messages yet." in rendered


def test_chat_transcript_empty_content_renders_empty_state():
    buffer = io.StringIO()
    console = Console(file=buffer, force_terminal=False, color_system=None)
    transcript = ChatTranscript(console=console)
    transcript.add_message("assistant", "   ")
    assert "No message content." in buffer.getvalue()


def test_chat_transcript_normal_messages_unaffected():
    buffer = io.StringIO()
    console = Console(file=buffer, force_terminal=False, color_system=None)
    transcript = ChatTranscript(console=console)
    transcript.add_message("user", "hello")
    assert "You: hello" in buffer.getvalue()
    assert "No message content." not in buffer.getvalue()
