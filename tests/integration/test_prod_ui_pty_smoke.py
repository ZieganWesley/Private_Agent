"""PTY smoke test for the production UI's ready surface."""

from __future__ import annotations

import re
import sys

import pytest
from pty_cli import PROMPT_MARKER, ansi_screen, plain_text, run_cli_in_pty
from rich.cells import cell_len

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="PTY tests require a POSIX terminal"
)


def _unwrapped(screen: str) -> str:
    """Remove panel borders and wrap whitespace so folded values can be read."""
    return re.sub(r"[│\s]", "", screen)


@pytest.mark.parametrize("width", [80, 100, 160])
def test_prod_ui_pty_smoke_captures_ready_header_user_prompt_and_input_pane(
    tmp_path, width
):
    raw, _ = run_cli_in_pty(tmp_path, width=width)
    plain = plain_text(raw)
    screen = ansi_screen(raw)

    assert "READY · Local-first AI assistant" in plain, plain
    assert "Model & Runtime Info" in plain, plain
    assert "User:" in plain, plain
    assert "You ›" in screen, screen
    assert "[Context & Caps]" in screen, screen
    assert "Caps:" in screen, screen
    assert str(tmp_path / "workspace") in _unwrapped(screen), screen


def _resize_run(tmp_path, size: tuple[int, int]) -> str:
    raw, _ = run_cli_in_pty(
        tmp_path,
        width=100,
        replies=((PROMPT_MARKER, b"exit\r"),),
        extra_env={"PA_REAL_PROMPT": "1"},
        resize=size,
        resize_delay=0.5,
        reply_delay=0.5,
        emulate_cpr=True,
    )
    return ansi_screen(raw)


def test_prod_ui_pty_refreshes_the_chat_layout_after_a_width_resize(tmp_path):
    screen = _resize_run(tmp_path, (34, 160))
    ribbon = [line for line in screen.splitlines() if "Live Status Ribbon" in line]

    assert ribbon, screen
    assert len(ribbon) == 1, screen
    assert cell_len(ribbon[0]) == 160, screen
    assert "[Context & Caps]" in screen, screen


def test_prod_ui_pty_refreshes_the_chat_layout_after_a_height_resize(tmp_path):
    screen = _resize_run(tmp_path, (40, 100))
    lines = screen.splitlines()

    assert screen.count("Live Status Ribbon") == 1, screen
    conversation_top = next(
        index for index, line in enumerate(lines) if "Conversation" in line
    )
    conversation_bottom = next(
        index
        for index in range(conversation_top + 1, len(lines))
        if lines[index].startswith("╰")
    )
    ribbon_top = next(
        index for index, line in enumerate(lines) if "Live Status Ribbon" in line
    )
    ribbon_bottom = next(
        index
        for index in range(ribbon_top + 1, len(lines))
        if lines[index].startswith("╰")
    )

    conversation_height = conversation_bottom - conversation_top + 1
    ribbon_height = ribbon_bottom - ribbon_top + 1
    # Conversation (flexible) + input (3 rows) + ribbon must fill the new height.
    assert conversation_height + 3 + ribbon_height == 40, screen
