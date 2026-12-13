"""PTY proof that startup/configuration menus render once and Ctrl+C aborts."""

from __future__ import annotations

import sys

import pytest
from pty_cli import PROMPT_MARKER, plain_text, run_cli_in_pty

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="PTY tests require a POSIX terminal"
)


def _base_env():
    return {"PA_PTY_REAL_MENUS": "1"}


def _run(tmp_path, driver, *, extra_env=None):
    env = _base_env()
    if extra_env:
        env.update(extra_env)
    replies = ((b"?", driver),)
    return run_cli_in_pty(tmp_path, replies=replies, extra_env=env)


def test_pty_real_menus_render_once_and_advance(tmp_path):
    # Answer each question when its own prompt appears, so a slow stage can
    # never consume the answer meant for the next menu.
    raw, _ = run_cli_in_pty(
        tmp_path,
        replies=(
            (b"Resume latest", b"n\n"),
            (b"Agent Permission Mode", b"2\n"),
            (b"Choose provider", b"1\n"),
            (b"Select model choice", b"1\n"),
            (b"Enter chat window now?", b"y\n"),
            (PROMPT_MARKER, b"exit\n"),
        ),
        extra_env=_base_env(),
        reply_delay=0.2,
    )
    plain = plain_text(raw)

    assert "Resume latest" in plain, plain
    assert "Agent Permission Mode" in plain, plain
    assert "Choose provider" in plain, plain
    assert "Select model" in plain, plain
    assert "Configuration Complete" in plain, plain
    assert "Goodbye." in plain, plain

    assert plain.count("Agent Permission Mode") == 1, plain
    assert plain.count("Choose provider [") == 1, plain
    assert plain.count("Select model choice [") == 1, plain


def test_pty_ctrl_c_at_permission_aborts(tmp_path):
    def drive(d):
        d.write(b"n\n")
        d.wait_for("Agent Permission Mode")
        d.write(b"\x03")
        d.wait_for("Interrupted by user")

    replies = ((b"?", drive),)
    raw, _ = run_cli_in_pty(
        tmp_path, replies=replies, extra_env={"PA_PTY_REAL_MENUS": "1"}
    )
    plain = plain_text(raw)

    assert "Interrupted by user" in plain, plain
    assert "Goodbye." in plain, plain
    assert "Choose provider" not in plain, plain
    assert "Select model" not in plain, plain
    assert "Configuration Complete" not in plain, plain


def test_pty_ctrl_c_at_provider_aborts(tmp_path):
    def drive(d):
        d.write(b"n\n")
        d.wait_for("Agent Permission Mode")
        d.write(b"2\n")
        d.wait_for("Choose provider")
        d.write(b"\x03")
        d.wait_for("Interrupted by user")

    replies = ((b"?", drive),)
    raw, _ = run_cli_in_pty(
        tmp_path, replies=replies, extra_env={"PA_PTY_REAL_MENUS": "1"}
    )
    plain = plain_text(raw)

    assert "Interrupted by user" in plain, plain
    assert "Goodbye." in plain, plain
    assert "Select model" not in plain, plain
    assert "Configuration Complete" not in plain, plain
    assert "Choose provider" in plain, plain
