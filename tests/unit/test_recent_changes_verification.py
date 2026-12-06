"""Verification tests for recent UI, power, mode, RAG, and input updates."""

from __future__ import annotations

import os
import time
from io import StringIO
from types import SimpleNamespace

from rich.console import Console


def test_start_session_surface_accepts_explicit_and_default_mode():
    from ui.session_ui import start_session_surface

    console = Console(file=StringIO(), width=120, no_color=True)
    ui_chat, _ = start_session_surface(
        console=console,
        status_bar=False,
        model="m",
        permission="auto",
        provider="Local",
        thinking_enabled=False,
        thinking_effort="med",
        skills_count=0,
        capabilities={},
        rag_enabled=False,
        internet_online=True,
        internet_allowed=True,
        workspace_root=".",
        skills={},
        input_history=None,
        non_interactive=True,
        show_welcome=False,
        mode="chat",
    )
    assert ui_chat._current_state().mode == "chat"

    ui_rag, _ = start_session_surface(
        console=console,
        status_bar=False,
        model="m",
        permission="auto",
        provider="Local",
        thinking_enabled=False,
        thinking_effort="med",
        skills_count=0,
        capabilities={},
        rag_enabled=True,
        internet_online=True,
        internet_allowed=True,
        workspace_root=".",
        skills={},
        input_history=None,
        non_interactive=True,
        show_welcome=False,
    )
    assert ui_rag._current_state().mode == "rag"

    ui_agentic, _ = start_session_surface(
        console=console,
        status_bar=False,
        model="m",
        permission="auto",
        provider="Local",
        thinking_enabled=False,
        thinking_effort="med",
        skills_count=0,
        capabilities={},
        rag_enabled=False,
        internet_online=True,
        internet_allowed=True,
        workspace_root=".",
        skills={},
        input_history=None,
        non_interactive=True,
        show_welcome=False,
        mode="agentic",
    )
    assert ui_agentic._current_state().mode == "agentic"


def test_start_chat_surface_binds_mode_without_typeerror(tmp_path):
    from agent.session.session_orchestration import start_chat_surface
    from sandbox import SandboxManager

    SandboxManager.set_root(tmp_path)

    setup = SimpleNamespace(
        rag_detail="",
        rag_pending=False,
        rag_signature=None,
    )
    selection = SimpleNamespace(
        provider_type="local",
        selected_model="test-model",
        capabilities={"tools": "yes"},
    )
    console = Console(file=StringIO(), width=120, no_color=True)

    ui_chat, _ = start_chat_surface(
        setup=setup,
        selection=selection,
        console=console,
        model="test-model",
        permission="auto",
        provider="Local",
        thinking_enabled=False,
        thinking_effort="med",
        skills={},
        capabilities={"tools": "yes"},
        rag_active=False,
        input_history=None,
        non_interactive=True,
        llm=None,
        show_welcome=False,
    )
    assert ui_chat._current_state().mode == "chat"

    ui_rag, _ = start_chat_surface(
        setup=setup,
        selection=selection,
        console=console,
        model="test-model",
        permission="auto",
        provider="Local",
        thinking_enabled=False,
        thinking_effort="med",
        skills={},
        capabilities={"tools": "yes"},
        rag_active=True,
        input_history=None,
        non_interactive=True,
        llm=None,
        show_welcome=False,
    )
    assert ui_rag._current_state().mode == "rag"


def test_adaptive_power_profile_and_ribbon_status_pill(monkeypatch):
    from ui.chat_screen import ChatScreenUI
    from ui.console import resolve_style
    from ui.power_profile import AdaptivePowerManager
    from ui.state import StatusState

    monkeypatch.delenv("PRIVATE_AGENT_REDUCED_MOTION", raising=False)
    monkeypatch.delenv("PRIVATE_AGENT_ACCESSIBLE", raising=False)

    pm = AdaptivePowerManager()
    now = time.monotonic()
    assert pm.current_profile(now=now).mode == "performance"
    assert pm.current_profile(now=now + 4.0).mode == "balanced"
    assert pm.current_profile(now=now + 20.0).mode == "powersave"
    pm.set_module_active("turn", True)
    assert pm.current_profile(now=now + 20.0).mode == "performance"
    pm.set_module_active("turn", False)

    screen = ChatScreenUI(
        Console(file=StringIO(), width=160, no_color=True),
        state_provider=lambda: StatusState(
            provider="Local",
            model="m",
            processing=True,
            rag_enabled=False,
        ),
    )
    rows = screen._ribbon_lines(120)
    assert len(rows) == 2
    joined = "\n".join(rows)
    assert "▸ BUSY" in joined
    assert "chat" in joined
    assert "pwr:" in joined
    assert "on bright_yellow" in str(resolve_style("ribbon.status.busy"))


def test_ctrl_shift_copy_paste_and_mid_turn_expand(tmp_path, monkeypatch):
    from agent import tool_display
    from agent.input_channel import InputChannel
    from agent.turn_control import TurnController
    from ui.chat_screen import ChatScreenUI

    screen = ChatScreenUI(
        Console(file=StringIO(), width=100, no_color=True),
        workspace_root=tmp_path,
    )
    read_fd, write_fd = os.pipe()
    os.write(write_fd, b"\x1b[99;6u\x1b[118;6u\x1b[200~safe\x03paste\x1b[201~\r")
    os.close(write_fd)
    try:
        assert screen._consume_stream(read_fd, live=True) == "safepaste"
    finally:
        os.close(read_fd)

    tool_display.record_tool_result("grep", "line-a\nline-b")
    ctrl = TurnController()
    printed = []
    fake_ui = SimpleNamespace(print=lambda item: printed.append(item))
    ch = InputChannel(
        ctrl, screen=screen, session_ui=fake_ui, enabled=True, is_tty=True
    )
    ch.submit("/expand")
    assert printed
    assert ctrl.drain() == []


def test_think_alias_removed_and_thinking_remains():
    from agent.commands.registry import SLASH_COMMANDS

    assert "/thinking" in SLASH_COMMANDS
    assert "/think-status" in SLASH_COMMANDS
    assert "/think" not in SLASH_COMMANDS


def test_ribbon_think_off_none_and_realtime_tool_counter():
    from ui.chat_screen import ChatScreenUI
    from ui.session_ui import SessionUI, notify_tool_call

    console = Console(file=StringIO(), width=120, height=30, no_color=True)
    ui = SessionUI(console=console, status_bar=False)
    ui.bind(
        model="m",
        provider="Local",
        thinking_enabled=False,
        thinking_effort="medium",
        rag_enabled=False,
    )
    screen = ChatScreenUI(console, ui._current_state)
    ui.attach_screen(screen)

    from rich.text import Text

    off_text = Text.from_markup("\n".join(screen._ribbon_lines(120))).plain
    assert "think:off(none)" in off_text
    assert "rag:off" in off_text
    assert "tools:0" in off_text

    ui.bind(thinking_enabled=True, thinking_effort="high")
    notify_tool_call()
    on_text = Text.from_markup("\n".join(screen._ribbon_lines(120))).plain
    assert "think:on(high)" in on_text
    assert "tools:1" in on_text
    ui.close()


def test_up_down_arrows_cycle_input_history_and_effort_cycles_all_three(tmp_path):
    from prompt_toolkit.history import InMemoryHistory

    from ui.chat_screen import ChatScreenUI
    from ui.completion import CommandCompleter

    hist = InMemoryHistory()
    hist.append_string("first query")
    hist.append_string("second query")

    completer = CommandCompleter(
        tmp_path,
        commands={"/thinking": "Toggle thinking", "/effort": "Set effort"},
        supported_efforts=("low", "medium", "high"),
    )
    screen = ChatScreenUI(
        Console(file=StringIO(), width=100, height=30, no_color=True),
        workspace_root=tmp_path,
        input_history=hist,
        completer=completer,
    )

    read_fd, write_fd = os.pipe()
    os.write(write_fd, b"\x1b[A\x1b[A\x1b[B\r")
    os.close(write_fd)
    try:
        assert screen._consume_stream(read_fd, live=False) == "second query"
    finally:
        os.close(read_fd)

    read_fd2, write_fd2 = os.pipe()
    os.write(write_fd2, b"/effort \t\t\t\r")
    os.close(write_fd2)
    try:
        assert screen._consume_stream(read_fd2, live=False) == "/effort high"
    finally:
        os.close(read_fd2)
