"""PTY test that drives a bash command surface through the production UI."""

from __future__ import annotations

import sys

import pytest
from pty_cli import PROMPT_MARKER, plain_text, run_cli_in_pty

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="PTY tests require a POSIX terminal"
)


def test_prod_ui_pty_drives_bash_command_surface(tmp_path):
    raw, _ = run_cli_in_pty(
        tmp_path,
        width=100,
        replies=((PROMPT_MARKER, b"hello\r"), (PROMPT_MARKER, b"exit\r")),
        extra_env={"PA_PTY_SHELL_TOOL_CALL": "1"},
    )
    plain = plain_text(raw)

    assert "PTY_SHELL_OK" in plain, plain
    assert "shell command completed" in plain, plain
