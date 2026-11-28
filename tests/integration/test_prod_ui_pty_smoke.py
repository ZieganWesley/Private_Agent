"""PTY smoke test for the production UI's ready surface."""

from __future__ import annotations

import re
import sys

import pytest
from pty_cli import ansi_screen, plain_text, run_cli_in_pty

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
