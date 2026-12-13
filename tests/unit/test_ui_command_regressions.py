"""Regression tests for UI command interactions, turn-loop continuity, and maintenance."""

from __future__ import annotations

import contextlib
import inspect
import io
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from rich.console import Console
from rich.text import Text


def test_session_run_turns_keeps_loop_on_turn_error_and_closes_on_switch() -> None:
    """Turn interrupts/errors must stay in the chat loop rather than re-opening config."""
    from agent.session import session_run_turns, session_turn_commands

    loop_source = Path(inspect.getfile(session_run_turns)).read_text(encoding="utf-8")
    command_source = Path(inspect.getfile(session_turn_commands)).read_text(
        encoding="utf-8"
    )
    assert "    while True:\n        try:" in loop_source
    assert "session_ui.close()\n        model_selection_failed = True" in command_source
    assert 'user_input.lower().startswith(\n        "/maintenance "' in command_source


def test_maintenance_prompt_markup_escapes_literal_brackets() -> None:
    """Literal brackets in maintenance prompts must not be eaten by Rich markup."""
    from rich.markup import MarkupError

    p1 = (
        "[info]Maintenance[/info] "
        "\\[memory commands / learn ... / rag status|list|reindex|reset / done]: "
    )
    p2 = (
        "[warning]Local data reset: \\[1] Chroma knowledge index, "
        "\\[2] SQLite conversation memory, \\[3] both (Enter to skip): [/warning]"
    )
    try:
        t1 = Text.from_markup(p1)
        t2 = Text.from_markup(p2)
    except MarkupError as exc:  # pragma: no cover - regression guard
        pytest.fail(f"Maintenance prompt failed Rich markup parsing: {exc}")

    assert (
        "[memory commands / learn ... / rag status|list|reindex|reset / done]:"
        in t1.plain
    )
    assert "[1] Chroma knowledge index" in t2.plain
    assert "[2] SQLite conversation memory" in t2.plain
    assert "[3] both" in t2.plain


@pytest.mark.asyncio
async def test_learning_maintenance_async_uses_injected_ask_reader() -> None:
    """Async learning maintenance should route confirmation prompts through `ask`."""
    from agent.learning import _run_learning_maintenance_async

    memory = MagicMock()
    prompts: list[str] = []

    async def fake_ask(prompt: str) -> str:
        prompts.append(prompt)
        return "LEARNING ON"

    await _run_learning_maintenance_async(memory, "learn on", ask=fake_ask)
    assert prompts == ["Type LEARNING ON to confirm: "]
    memory.set_learning_enabled.assert_called_once_with(True)


def test_help_command_skips_raw_input_paging_when_chat_screen_active(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Inside ChatScreenUI, /help must print the styled tree without blocking on input()."""
    from agent import interactive
    from agent.commands.help import print_help
    from ui import chat_screen as cs
    from ui.chat_screen import ChatScreenUI
    from ui.session_ui import SessionUI

    buf = io.StringIO()
    con = Console(
        file=buf, width=100, height=12, force_terminal=True, color_system=None
    )
    sui = SessionUI(console=con, status_bar=False)
    screen = ChatScreenUI(con, sui._current_state)

    called = False

    def fail_wait(*_args, **_kwargs) -> bool:
        nonlocal called
        called = True
        return False

    monkeypatch.setattr(interactive, "wait_for_next_help_page", fail_wait)
    monkeypatch.setattr(cs, "_ACTIVE_SCREEN", screen)
    screen._started = True
    try:
        print_help(sui, grouped=True, non_interactive=False, console=con)
    finally:
        screen._started = False

    assert not called


@pytest.mark.asyncio
async def test_prompt_tool_approval_suspends_chat_screen_before_rendering(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Tool approval must suspend ChatScreenUI before printing diffs and prompting."""
    from agent.permissions import prompt_tool_approval
    from ui import chat_screen as cs

    events: list[str] = []

    class FakeScreen:
        @contextlib.contextmanager
        def console_prompt(self):
            events.append("suspend")
            try:
                yield
            finally:
                events.append("resume")

    class FakeConsole:
        def print(self, *_args, **_kwargs) -> None:
            events.append("print")

        def input(self, *_args, **_kwargs) -> str:
            events.append("input")
            return "y"

    monkeypatch.setattr(cs, "_ACTIVE_SCREEN", FakeScreen())
    approved = await prompt_tool_approval(
        console=FakeConsole(),
        name="edit_local_file",
        description="Edit a file",
        safe_args={"path": "foo.py"},
    )
    assert approved is True
    assert events[0] == "suspend"
    assert events[-1] == "resume"
    assert "print" in events[1:-1]
    assert "input" in events[1:-1]


def test_terminal_shell_preserves_primary_screen_and_restores_on_exit() -> None:
    """TerminalShell must enter alt-screen once and restore cleanly on exit."""
    from ui.terminal_shell import TerminalShell, terminal_shell_active

    calls: list[bool] = []

    class FakeConsole:
        def set_alt_screen(self, enabled: bool) -> bool:
            calls.append(enabled)
            return True

    assert not terminal_shell_active()
    with TerminalShell(FakeConsole(), enabled=True):
        assert terminal_shell_active()
        assert calls == [True]
    assert not terminal_shell_active()
    assert calls == [True, False]


def test_menu_and_session_picker_reject_non_ascii_digits() -> None:
    """Unicode superscripts like '²' have .isdigit() == True and must not crash int()."""
    from ui.menu import select_menu
    from ui.session_picker import RecentSession, select_recent_session

    buf = io.StringIO()
    con = Console(
        file=buf, width=80, height=24, force_terminal=False, color_system=None
    )

    chosen = select_menu(
        "Mode",
        [("a", "Alpha"), ("b", "Beta")],
        console=con,
        input_fn=lambda _p: "²",
        default="a",
    )
    assert chosen == "a"

    answers = iter(["²", "n"])
    picked = select_recent_session(
        con,
        [RecentSession("sess_1", "now", "model", 1, "focus")],
        input_fn=lambda _p: next(answers),
    )
    assert picked is None


def test_chat_screen_sigwinch_sets_pending_flag_without_deadlock() -> None:
    """SIGWINCH must only set _resize_pending rather than acquiring locks in a signal handler."""
    from ui.chat_screen import ChatScreenUI

    con = Console(file=io.StringIO(), width=80, height=24, no_color=True)
    screen = ChatScreenUI(con)
    assert not screen._resize_pending
    screen._on_sigwinch(0, None)
    assert screen._resize_pending
    screen._flush_pending_resize()
    assert not screen._resize_pending


def test_chat_screen_line_scrolling_reaches_top_of_single_long_block() -> None:
    """Line-level scrolling must reach the top lines of a single long assistant reply."""
    from ui.chat_screen import ChatScreenUI

    con = Console(file=io.StringIO(), width=90, height=24, no_color=True)
    screen = ChatScreenUI(con)
    long_reply = "\n\n".join(f"Line {i:02d}: body text" for i in range(1, 61))
    screen.add_assistant(long_reply)

    # At live tail, bottom lines are visible and Line 01 has scrolled off top
    tail_buf = io.StringIO()
    Console(file=tail_buf, width=90, height=24, no_color=True).print(screen.render())
    tail_out = tail_buf.getvalue()
    assert "Line 60:" in tail_out
    assert "Line 01:" not in tail_out

    # Scroll up by lines (e.g. 50 lines) -> Line 01 becomes reachable inside the same block!
    screen.scroll_lines(120)
    top_buf = io.StringIO()
    Console(file=top_buf, width=90, height=24, no_color=True).print(screen.render())
    top_out = top_buf.getvalue()
    assert "Line 01:" in top_out
    assert "Line 60:" not in top_out
    assert "Scrolled +" in top_out


def test_chat_screen_accessible_and_sanitized_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ChatScreenUI ribbon must drop emojis in accessible mode; startup/session_picker must strip ANSI."""
    from ui.chat_screen import ChatScreenUI
    from ui.session_picker import RecentSession, recent_sessions_table
    from ui.startup import runtime_info_panel

    monkeypatch.setenv("PRIVATE_AGENT_ACCESSIBLE", "1")
    con = Console(file=io.StringIO(), width=120, height=30, no_color=True)
    screen = ChatScreenUI(con)
    rows = "\n".join(screen._ribbon_lines(120))
    for emoji in ("🧠", "🔐", "🧰", "⚙️", "🌐", "📊", "📁", "🔎", "📚", "⏳"):
        assert emoji not in rows
    assert "[READY]" in rows

    panel = runtime_info_panel(
        model="m\x1b[2J",
        provider="p",
        permission="auto",
        isolation="bwrap",
        workspace="/tmp/\x1b]0;evil\x07ws",
        rag="disabled",
        rag_active=False,
        skills=0,
    )
    buf = io.StringIO()
    Console(file=buf, width=120, no_color=True).print(panel)
    assert "\x1b" not in buf.getvalue()

    sess_panel = recent_sessions_table(
        [RecentSession("s1", "now", "m\x1b[31m", 1, "focus\x1b[2J")]
    )
    buf2 = io.StringIO()
    Console(file=buf2, width=120, no_color=True).print(sess_panel)
    assert "\x1b" not in buf2.getvalue()


def test_mid_turn_expand_shows_full_output_without_steering() -> None:
    """Running /expand or /last mid-turn must print the full result immediately, not steer."""
    from agent import tool_display
    from agent.input_channel import InputChannel
    from agent.turn_control import TurnController

    tool_display._RECENT_TOOL_RESULTS.clear()
    long_payload = "HEAD\n" + ("x" * 2000) + "\nTAIL_MARKER"
    tool_display.record_tool_result("read_local_file", long_payload)

    buf = io.StringIO()
    con = Console(file=buf, width=120, no_color=True)

    class FakeSessionUI:
        def print(self, *args, **kwargs) -> None:
            con.print(*args, **kwargs)

    controller = TurnController()
    controller.begin_turn()
    controller.set_state("tool_running")
    channel = InputChannel(controller, session_ui=FakeSessionUI())

    channel.submit("/expand")
    assert controller.queued_count == 0
    out = buf.getvalue()
    assert "Full Tool Output" in out
    assert "HEAD" in out
    assert "TAIL_MARKER" in out


def test_ribbon_groups_and_highlights_busy_status(monkeypatch):
    from ui.chat_screen import ChatScreenUI
    from ui.console import resolve_style
    from ui.state import StatusState

    monkeypatch.delenv("PRIVATE_AGENT_ACCESSIBLE", raising=False)
    screen = ChatScreenUI(
        Console(record=True, width=160, no_color=True),
        state_provider=lambda: StatusState(
            provider="Local(llama.cpp)",
            model="qwen3-5-2B-Q4_K_M",
            context_tokens=1280,
            context_maximum=8192,
            processing=True,
        ),
    )
    rows = screen._ribbon_lines(120)
    assert len(rows) == 2
    joined = "\n".join(rows)
    assert "▸ BUSY" in joined
    assert "pwr:" in joined
    assert "│" in joined
    assert "on bright_yellow" in str(resolve_style("ribbon.status.busy"))


def test_preselect_multiple_rag_routes_prompts_only_when_multiple(monkeypatch):
    from types import SimpleNamespace

    import rag.rag_routes as rr

    emb_a = rr.ModelRoute("embedding", "llama.cpp", "emb-a", "http://127.0.0.1:1")
    emb_b = rr.ModelRoute("embedding", "llama.cpp", "emb-b", "http://127.0.0.1:2")
    rer_a = rr.ModelRoute("reranker", "llama.cpp", "rer-a", "http://127.0.0.1:3")

    monkeypatch.setattr(rr, "embedding_routes", lambda *_a, **_k: (emb_a, emb_b))
    monkeypatch.setattr(rr, "rerank_routes", lambda *_a, **_k: (rer_a,))
    called = []
    monkeypatch.setattr(
        rr,
        "choose_embedding_route",
        lambda routes, **_k: called.append(("emb", len(routes))) or routes[1],
    )
    monkeypatch.setattr(
        rr,
        "choose_rerank_route",
        lambda routes, **_k: called.append(("rer", len(routes))) or routes[0],
    )
    res = rr.preselect_multiple_rag_routes(
        runtimes=(),
        registry=SimpleNamespace(),
        console=Console(record=True, no_color=True),
        interactive=True,
    )
    assert res == (emb_b, rer_a)
    assert called == [("emb", 2), ("rer", 1)]


def test_dynamic_session_mode_chat_rag_agentic():
    from ui.config_flow import build_configuration_summary
    from ui.state import StatusState

    assert StatusState(rag_enabled=False).mode == "chat"
    assert StatusState(rag_enabled=True).mode == "rag"
    assert StatusState(mode="agentic", rag_enabled=False).mode == "agentic"

    chat_summary = build_configuration_summary(
        provider="Local",
        model="m",
        permission="auto",
        workspace="/tmp",
        rag_path="",
        rag_active=False,
        rag_pending=False,
        session_id="s1",
    )
    rag_summary = build_configuration_summary(
        provider="Local",
        model="m",
        permission="auto",
        workspace="/tmp",
        rag_path="/tmp/docs",
        rag_active=False,
        rag_pending=True,
        session_id="s1",
    )
    out_chat = Console(record=True, width=120, no_color=True)
    out_chat.print(chat_summary)
    assert "chat" in out_chat.export_text()

    out_rag = Console(record=True, width=120, no_color=True)
    out_rag.print(rag_summary)
    assert "rag" in out_rag.export_text()
