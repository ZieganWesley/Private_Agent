"""Focused tests for the production full-screen chat surface."""

from __future__ import annotations

import asyncio
from io import StringIO

from rich.console import Console
from rich.text import Text

from ui.chat_screen import ChatScreenUI
from ui.console import ThemedConsole
from ui.state import StatusState


def _render(layout) -> str:
    output = StringIO()
    Console(file=output, width=100, no_color=True).print(layout)
    return output.getvalue()


def test_chat_screen_has_conversation_input_and_live_ribbon_panes():
    console = Console(file=StringIO(), width=100, height=30, no_color=True)
    screen = ChatScreenUI(
        console,
        lambda: StatusState(
            model="local-model",
            context_tokens=4,
            context_maximum=10,
            permission_mode="auto",
            provider="Local (llama.cpp)",
            thinking_enabled=True,
            skills_count=3,
            capabilities={"tools": "yes"},
        ),
    )
    screen.add_user("inspect the repository")
    screen.add_assistant("The repository is ready.")

    layout = screen.render()

    assert layout["chat"].name == "chat"
    assert layout["input"].name == "input"
    assert layout["ribbon"].name == "ribbon"
    rendered = _render(layout)
    for expected in (
        "Conversation",
        "Auto-scroll active · History: 2 block(s)",
        "User: inspect the repository",
        "AI",
        "The repository is ready.",
        "You ›",
        "Status",
        "● READY",
        "Local (llama.cpp)/local-model",
        "rag",
        "think:on(med)",
        "perm:auto",
        "net:allow",
        "ctx:40% (4/10)",
        "tools:0",
        "bg:0",
        "ws:on",
        "rag:on",
        "skills:3",
        "caps:T✓ F- S- R- V- A-",
    ):
        assert expected in rendered, expected


def test_chat_screen_keeps_user_text_literal():
    console = Console(file=StringIO(), width=100, height=30, no_color=True)
    screen = ChatScreenUI(console)
    screen.add_user("[bold]not markup[/bold]")

    rendered = _render(screen.render())

    assert "[bold]not markup[/bold]" in rendered


def test_chat_screen_show_renders_layout_without_clearing():
    output = StringIO()
    console = Console(file=output, width=100, height=30, no_color=True)
    screen = ChatScreenUI(console)
    screen.add_user("hello")

    screen.show()

    rendered = output.getvalue()
    assert "Conversation" in rendered
    assert "You ›" in rendered
    assert "Status" in rendered
    assert "User: hello" in rendered


def test_chat_screen_busy_state_matches_reference_ribbon():
    console = Console(file=StringIO(), width=100, height=30, no_color=True)
    screen = ChatScreenUI(console)
    screen.add_user("hello")
    screen.set_processing(True)

    rendered = _render(screen.render())

    assert "Model is responding..." in rendered
    assert "▸ BUSY" in rendered
    assert "You ›" not in rendered


def test_ribbon_keeps_every_group_visible_at_80_columns():
    console = Console(file=StringIO(), width=80, height=30, no_color=True)
    screen = ChatScreenUI(
        console,
        lambda: StatusState(
            model="local-model",
            provider="Local (llama.cpp)",
            permission_mode="manual",
            context_tokens=1590,
            context_maximum=2731,
            thinking_enabled=False,
            skills_count=3,
            capabilities={"tools": "yes"},
        ),
    )
    screen.add_user("hello")

    output = StringIO()
    Console(file=output, width=80, height=30, no_color=True).print(screen.render())
    rendered = output.getvalue()

    for expected in (
        "● READY",
        "ctx:58% (1,590/2,731)",
        "ws:on",
        "rag:on",
        "skills:3",
        "caps:T✓ F- S- R- V- A-",
    ):
        assert expected in rendered, expected
    assert screen.render()["ribbon"].size == len(screen._ribbon_lines(80)) + 2


def test_ribbon_uses_two_content_rows_at_160_columns():
    console = Console(file=StringIO(), width=160, height=30, no_color=True)
    screen = ChatScreenUI(console)

    # Wide terminals fit on 1 line; medium (e.g. 120 cols) fold to 2 lines;
    # very narrow (< 80 cols) collapse to 1 compact primary status line.
    assert len(screen._ribbon_lines(220)) == 1
    assert len(screen._ribbon_lines(120)) == 2
    assert len(screen._ribbon_lines(60)) == 1
    assert screen.render()["ribbon"].size == len(screen._ribbon_lines(160)) + 2


def test_chat_screen_read_line_uses_reader_and_clears_buffer():
    screen = ChatScreenUI(Console(file=StringIO(), width=100, height=30))
    screen._started = True

    async def reader() -> str:
        assert screen.prompt_active
        assert screen.input_buffer == ""
        return "  inspect this  "

    screen._prompt_reader = reader
    assert asyncio.run(screen.read_line()) == "inspect this"
    assert not screen.prompt_active
    assert screen.input_buffer == ""


def test_chat_screen_captures_console_prints_into_the_transcript():
    output = StringIO()
    console = ThemedConsole(file=output, width=100, height=30, no_color=True)
    screen = ChatScreenUI(console)
    screen._started = True

    import ui.chat_screen as chat_screen

    previous = chat_screen._ACTIVE_SCREEN
    chat_screen._ACTIVE_SCREEN = screen
    try:
        console.print("captured [bold]line[/bold]")
    finally:
        chat_screen._ACTIVE_SCREEN = previous

    assert len(screen.history) == 1
    assert isinstance(screen.history[0], Text)
    assert screen.history[0].plain == "captured line"
    assert output.getvalue() == ""


def test_chat_screen_reset_restores_only_the_banner():
    console = Console(file=StringIO(), width=100, height=30, no_color=True)
    screen = ChatScreenUI(console)
    screen.add_user("old request")
    screen.add_assistant("old reply")
    screen.scroll_offset = 2

    screen.reset_with_banner(Text("banner"))

    assert len(screen.history) == 1
    assert isinstance(screen.history[0], Text)
    assert screen.history[0].plain == "banner"
    assert screen.scroll_offset == 0
    assert screen.streaming_renderable is None


def test_chat_screen_scrolling_clamps_to_history():
    console = Console(file=StringIO(), width=100, height=30, no_color=True)
    screen = ChatScreenUI(console)
    for index in range(5):
        screen.add_user(f"message {index}")

    screen.scroll_by(2)
    assert screen.scroll_offset == 2
    screen.scroll_by(100)
    assert screen.scroll_offset == 4
    screen.scroll_to_bottom()
    assert screen.scroll_offset == 0
    screen.scroll_to_top()
    assert screen.scroll_offset == 4


def test_chat_screen_commits_streamed_assistant_once():
    console = Console(file=StringIO(), width=100, height=30, no_color=True)
    screen = ChatScreenUI(console)

    assert not hasattr(screen, "_streaming_text")
    screen.begin_assistant_stream("local-model")
    assert screen.transcript.streaming is not None
    assert screen.transcript.streaming.content == ""
    screen.set_streaming_text("streamed reply")
    screen.commit_assistant_stream()

    assert screen.streamed_assistant
    assert len(screen.history) == 1
    assert screen.streaming_renderable is None
    screen.add_user("next request")
    assert not screen.streamed_assistant
    assert len(screen.history) == 2


def test_chat_screen_commit_reads_streaming_text_from_transcript_model():
    console = Console(file=StringIO(), width=100, height=30, no_color=True)
    screen = ChatScreenUI(console)

    screen.begin_assistant_stream("local-model")
    screen.transcript.replace_streaming(Text("draft"), content="transcript-owned reply")
    screen.commit_assistant_stream()

    assert screen.streamed_assistant
    assert len(screen.history) == 1
    assert "transcript-owned reply" in _render(screen.render())
    assert screen.transcript.streaming is None


def test_chat_screen_streaming_writes_through_transcript_model(monkeypatch):
    console = Console(file=StringIO(), width=100, height=30, no_color=True)
    screen = ChatScreenUI(console)
    calls = []

    replace_streaming = screen.transcript.replace_streaming
    clear_streaming = screen.transcript.clear_streaming

    def track_replace(renderable, *, content=""):
        calls.append(("replace", renderable, content))
        return replace_streaming(renderable, content=content)

    def track_clear():
        calls.append(("clear",))
        return clear_streaming()

    monkeypatch.setattr(screen.transcript, "replace_streaming", track_replace)
    monkeypatch.setattr(screen.transcript, "clear_streaming", track_clear)

    screen.set_streaming_text("draft answer")

    assert calls and calls[-1][0] == "replace"
    assert calls[-1][2] == "draft answer"
    assert screen.transcript.streaming is not None
    assert screen.transcript.streaming.content == "draft answer"
    assert screen.streaming_renderable is screen.transcript.streaming.renderable

    screen.set_streaming(None)

    assert calls[-1] == ("clear",)
    assert screen.transcript.streaming is None
    assert screen.streaming_renderable is None


def test_chat_screen_finalize_renders_when_stream_had_no_visible_text():
    console = Console(file=StringIO(), width=100, height=30, no_color=True)
    screen = ChatScreenUI(console)

    screen.begin_assistant_stream("local-model")
    screen.commit_assistant_stream()
    screen.finalize_assistant("recovered final answer")

    assert len(screen.history) == 1
    assert "recovered final answer" in _render(screen.render())


def test_chat_screen_finalize_upgrades_a_partial_stream_in_place():
    console = Console(file=StringIO(), width=100, height=30, no_color=True)
    screen = ChatScreenUI(console)

    screen.begin_assistant_stream("local-model")
    screen.set_streaming_text("partial")
    screen.commit_assistant_stream()
    screen.finalize_assistant("partial final answer")

    assert len(screen.history) == 1
    assert screen._last_assistant_text == "partial final answer"
    rendered = _render(screen.render())
    assert rendered.count("AI (local-model)") == 1
    assert "partial final answer" in rendered


def test_chat_screen_finalize_does_not_overwrite_later_tool_output():
    console = Console(file=StringIO(), width=100, height=30, no_color=True)
    screen = ChatScreenUI(console)

    screen.begin_assistant_stream("local-model")
    screen.set_streaming_text("partial")
    screen.commit_assistant_stream()
    screen.append(Text("tool output"))
    screen.finalize_assistant("partial final answer")

    assert len(screen.history) == 3
    assert "tool output" in _render(screen.render())
    assert "partial final answer" in _render(screen.render())


def test_chat_screen_processing_toggles_the_ribbon():
    console = Console(file=StringIO(), width=100, height=30, no_color=True)

    screen = ChatScreenUI(console)

    screen.set_processing(True)
    assert "▸ BUSY" in _render(screen.render())
    screen.set_processing(False)
    assert "● READY" in _render(screen.render())


def test_tuple_sized_console_does_not_crash_chat_screen_or_provider_selection():
    """A console whose ``size`` is a plain tuple must not crash size reads."""
    from io import StringIO

    from rich.console import Console

    class TupleConsole(Console):
        @property
        def size(self):
            return (80, 24)

    console = TupleConsole(file=StringIO(), width=80, height=24, no_color=True)

    from ui.chat_screen import ChatScreenUI

    screen = ChatScreenUI(console)
    # Chat-screen size paths (sync, pane width, ribbon width).
    assert screen._sync_console_size() == (80, 24)
    layout = screen.render()
    assert layout is not None

    # Provider-selection width path.
    from agent.provider_selection import _console_size

    assert _console_size(console)[0] == 80


def test_chat_screen_draws_at_minimum_and_degrades_below_it(monkeypatch):
    """80x24 is exact, and a later shrink repaints safely at the new size."""
    import os
    from io import StringIO

    from rich.console import Console

    from ui import chat_screen as chat_screen_mod
    from ui.chat_screen import ChatScreenUI

    current = {"size": (80, 24)}

    def terminal_size(fallback=(80, 24)):
        return os.terminal_size(current["size"])

    monkeypatch.setattr(chat_screen_mod.shutil, "get_terminal_size", terminal_size)
    console = Console(file=StringIO(), width=80, height=24, no_color=True)
    screen = ChatScreenUI(console)
    screen.add_user("hello at minimum")
    screen.add_assistant("reply at minimum")

    def rendered(width, height):
        output = StringIO()
        Console(file=output, width=width, height=height, no_color=True).print(
            screen.render()
        )
        return output.getvalue()

    minimum = rendered(80, 24)
    assert "Conversation" in minimum
    assert "Status" in minimum
    assert "hello at minimum" in minimum
    assert {len(line) for line in minimum.splitlines()} == {80}

    current["size"] = (60, 15)
    screen.resize()
    small = rendered(60, 15)
    assert "Conversation" in small
    assert "Status" in small
    assert "reply at minimum" in small
    assert "READY" in small
    assert {len(line) for line in small.splitlines()} == {60}

    current["size"] = (80, 24)
    screen.resize()
    restored = rendered(80, 24)
    assert "hello at minimum" in restored
    assert {len(line) for line in restored.splitlines()} == {80}
