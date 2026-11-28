"""PTY smoke test for the production UI's ready surface."""

from __future__ import annotations

import sys

import pytest
from pty_cli import ansi_screen, plain_text, run_cli_in_pty

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="PTY tests require a POSIX terminal"
)


def test_prod_ui_pty_smoke_captures_ready_header_user_prompt_and_input_pane(tmp_path):
    raw, _ = run_cli_in_pty(tmp_path)
    plain = plain_text(raw)
    screen = ansi_screen(raw)

    assert "READY · Local-first AI assistant" in plain, plain
    assert "Model & Runtime Info" in plain, plain
    assert "User:" in plain, plain
    assert "You ›" in screen, screen
