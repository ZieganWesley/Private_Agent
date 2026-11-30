"""The chat pane's command/file completion and live steering input."""

from __future__ import annotations

import os
from io import StringIO

import pytest
from rich.console import Console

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

    submitted = _feed(screen, b"/plx\x7f\r")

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

    assert "Live Status Ribbon" in rendered
    assert "[Context & Caps]" in rendered


@pytest.mark.parametrize("width", [80, 100])
def test_completion_hint_fits_at_narrow_widths(tmp_path, width):
    screen = _screen(tmp_path)
    screen.begin_live_input("Enter steers · /stop cancels · Tab completes")

    rendered = _render(screen, width=width)

    assert "You ›" in rendered
    assert "Live Status Ribbon" in rendered
