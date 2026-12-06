"""The chat pane's command/file completion and live steering input."""

from __future__ import annotations

import os
from io import StringIO
from types import SimpleNamespace

import pytest
from rich.console import Console

from sandbox import SandboxManager
from ui.chat_screen import ChatScreenUI
from ui.completion import CommandCompleter


def _render(
    screen: ChatScreenUI, *, width: int = 100, height: int | None = None
) -> str:
    output = StringIO()
    Console(file=output, width=width, height=height, no_color=True).print(
        screen.render()
    )
    return output.getvalue()


def _screen(tmp_path) -> ChatScreenUI:
    console = Console(file=StringIO(), width=100, height=30, no_color=True)
    return ChatScreenUI(
        console,
        workspace_root=tmp_path,
        completer=CommandCompleter(
            tmp_path,
            commands={"/help": "Show help.", "/plan": "Plan a task."},
            session_commands={"exit": "End the session."},
        ),
    )


def _feed(screen: ChatScreenUI, payload: bytes, *, live: bool = False):
    read_fd, write_fd = os.pipe()
    os.write(write_fd, payload)
    os.close(write_fd)
    try:
        return screen._consume_stream(read_fd, live=live)
    finally:
        os.close(read_fd)


def test_idle_pane_shows_the_input_space_before_a_prompt_is_read(tmp_path):
    screen = _screen(tmp_path)
    assert not screen.prompt_active

    rendered = _render(screen)

    assert "You ›" in rendered


def test_running_pane_keeps_the_input_space_when_live_input_is_active(tmp_path):
    screen = _screen(tmp_path)
    screen.set_processing(True)
    assert "You ›" not in _render(screen)

    screen.begin_live_input("Enter steers · /stop cancels")

    rendered = _render(screen)
    assert "You ›" in rendered
    assert "Enter steers · /stop cancels" in rendered
    assert screen.live_input_active


def test_typing_pending_command_renders_its_completions(tmp_path):
    screen = _screen(tmp_path)

    for char in "/pl":
        screen.input_buffer += char
        screen._refresh_suggestions()

    rendered = _render(screen)

    assert "❯ /plan" in rendered
    assert "Plan a task." in rendered
    assert screen._input_height() == 4


def test_tab_accepts_the_selected_completion_before_enter_submits(tmp_path):
    screen = _screen(tmp_path)

    submitted = _feed(screen, b"/pl\t explain\t\r")

    assert submitted == "/plan explain"


def test_arrow_keys_move_between_completions_instead_of_scrolling(tmp_path):
    screen = _screen(tmp_path)
    screen.input_buffer = "/"
    screen._refresh_suggestions()
    assert len(screen.suggestions) == 2

    _feed(screen, b"\x1b[B\t\r")

    assert screen.suggestions == ()
    assert screen.scroll_offset == 0


def test_up_arrow_moves_towards_the_first_completion(tmp_path):
    screen = _screen(tmp_path)
    screen.input_buffer = "/"
    screen._refresh_suggestions()
    assert [item.display for item in screen.suggestions] == ["/help", "/plan"]

    submitted = _feed(screen, b"\x1b[B\x1b[A\r\r")

    assert submitted == "/help"


def test_enter_fills_the_selected_completion_before_submitting(tmp_path):
    screen = _screen(tmp_path)

    submitted = _feed(screen, b"/pl\r\r")

    assert submitted == "/plan"


def test_enter_submits_a_command_typed_in_full(tmp_path):
    screen = _screen(tmp_path)

    submitted = _feed(screen, b"/help\r")

    assert submitted == "/help"


def test_escape_dismisses_completions_without_losing_the_line(tmp_path):
    screen = _screen(tmp_path)

    submitted = _feed(screen, b"/pl\x1b\r")

    assert submitted == "/pl"
    assert screen.suggestions == ()


def test_ctrl_u_clears_the_input_line(tmp_path):
    screen = _screen(tmp_path)

    _feed(screen, b"half typed\x15\rnext\r")

    assert screen.input_buffer == ""


def test_backspace_edits_the_line_before_it_is_submitted(tmp_path):
    screen = _screen(tmp_path)

    submitted = _feed(screen, b"/plx\x7f\x1b\r")

    assert submitted == "/pl"


def test_live_ctrl_c_stops_the_run_instead_of_killing_the_process(tmp_path):
    screen = _screen(tmp_path)
    screen.begin_live_input()

    assert _feed(screen, b"\x03", live=True) == "/stop"


def test_live_ctrl_c_clears_a_part_drawn_line_first(tmp_path):
    screen = _screen(tmp_path)
    screen.begin_live_input()

    submitted = _feed(screen, b"draft\x03\x03", live=True)

    assert submitted == "/stop"
    assert screen.input_buffer == ""


def test_live_enter_submits_steering_text(tmp_path):
    screen = _screen(tmp_path)
    screen.begin_live_input()

    assert _feed(screen, b"focus on the failing test\r", live=True) == (
        "focus on the failing test"
    )


def test_live_empty_enter_does_not_submit(tmp_path):
    screen = _screen(tmp_path)
    screen.begin_live_input()

    assert _feed(screen, b"\rsteer me\r", live=True) == "steer me"


def test_live_reader_returns_when_asked_to_stop(tmp_path):
    screen = _screen(tmp_path)
    screen._started = True
    screen.begin_live_input()

    assert (
        screen.read_live_line(should_stop=lambda: True, is_paused=lambda: False) is None
    )


def test_end_live_input_restores_the_prompt_and_clears_the_buffer(tmp_path):
    screen = _screen(tmp_path)
    screen.begin_live_input()
    screen.input_buffer = "leftover"

    screen.end_live_input()

    assert not screen.live_input_active
    assert screen.input_buffer == ""
    assert "Model is responding..." not in _render(screen)


def test_ribbon_survives_a_render_target_shorter_than_the_layout(tmp_path):
    screen = _screen(tmp_path)
    screen.add_user("hello")

    rendered = _render(screen, width=100, height=25)

    assert "Status" in rendered
    assert "caps:" in rendered


def test_session_surface_receives_the_shared_completion_catalogue(
    monkeypatch, tmp_path
):
    """The started pane completes the real commands, including custom ones."""
    from agent.session import session_orchestration

    workspace = tmp_path / "workspace"
    commands = workspace / ".private_agent" / "commands"
    commands.mkdir(parents=True)
    (commands / "ship.md").write_text("Release steps.", encoding="utf-8")
    monkeypatch.setattr(SandboxManager, "get_root", classmethod(lambda cls: workspace))
    captured: dict[str, object] = {}

    def fake_start_session_surface(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(), None

    monkeypatch.setattr(
        "ui.session_ui.start_session_surface", fake_start_session_surface
    )
    setup = SimpleNamespace(
        rag_label=str(tmp_path / "rag"),
        rag_enabled=True,
        workspace_label=str(workspace),
        workspace_enabled=True,
        permission_mode="auto",
        session_id="session_1",
        mode_label="Private Agent",
        thinking_enabled=False,
        thinking_effort="med",
        loaded_skills={},
        is_rag_active=True,
        rag_detail="",
    )
    selection = SimpleNamespace(
        provider_type="local",
        selected_model="local-model",
        selected_local_runtime=SimpleNamespace(name="llama.cpp"),
        capabilities={"tools": True},
        chat_history=[],
    )

    session_orchestration.start_chat_surface(
        setup=setup,
        selection=selection,
        console=Console(file=StringIO(), width=100, no_color=True),
        model="local-model",
        permission="auto",
        provider="Local (llama.cpp)",
        thinking_enabled=False,
        thinking_effort="med",
        skills={},
        capabilities={"tools": True},
        rag_active=True,
        input_history=None,
        non_interactive=False,
        llm=None,
        show_welcome=False,
    )

    completer = captured["completer"]
    assert isinstance(completer, CommandCompleter)
    assert [item.display for item in completer.suggestions("/he")] == ["/help"]
    assert [item.display for item in completer.suggestions("/sh")] == ["/ship"]


@pytest.mark.parametrize("width", [80, 100])
def test_completion_hint_fits_at_narrow_widths(tmp_path, width):
    screen = _screen(tmp_path)
    screen.begin_live_input("Enter steers · /stop cancels · Tab completes")

    rendered = _render(screen, width=width)

    assert "You ›" in rendered
    assert "Status" in rendered


@pytest.mark.parametrize(
    "seq",
    [
        b"\x1b[99;6u",
        b"\x1b[67;6u",
        b"\x1b[27;6;67~",
        b"\x1b[27;6;99~",
        b"\x1b[118;6u",
        b"\x1b[86;6u",
        b"\x1b[27;6;86~",
        b"\x1b[27;6;118~",
    ],
)
def test_ctrl_shift_copy_paste_chords_do_not_cancel_session(tmp_path, seq):
    screen = _screen(tmp_path)
    submitted = _feed(screen, seq + b"hello\r", live=False)
    assert submitted == "hello"

    screen_live = _screen(tmp_path)
    submitted_live = _feed(screen_live, seq + b"steer\r", live=True)
    assert submitted_live == "steer"


@pytest.mark.parametrize("seq", [b"\x03", b"\x1b[99;5u", b"\x1b[27;5;99~"])
def test_plain_ctrl_c_still_interrupts_idle_and_stops_live(tmp_path, seq):
    screen = _screen(tmp_path)
    with pytest.raises(KeyboardInterrupt):
        _feed(screen, seq, live=False)

    screen_live = _screen(tmp_path)
    assert _feed(screen_live, seq, live=True) == "/stop"


def test_bracketed_paste_ignores_embedded_ctrl_c_and_newlines(tmp_path):
    screen = _screen(tmp_path)
    submitted = _feed(
        screen,
        b"\x1b[200~line1\x03\nline2\x1b[201~\r",
        live=False,
    )
    assert submitted == "line1 line2"
