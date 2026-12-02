"""PTY proof that startup/configuration menus render once and Ctrl+C aborts."""

from __future__ import annotations

import sys

import pytest
from pty_cli import plain_text, run_cli_in_pty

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
    def drive(d):
        d.write(b"n\n")
        d.pump(2.0)
        d.write(b"2\n")
        d.pump(2.0)
        d.write(b"1\n")
        d.pump(2.0)
        d.write(b"1\n")
        d.pump(2.0)
        d.write(b"y\n")
        d.pump(2.0)
        d.write(b"exit\n")
        d.pump(1.0)

    raw, _ = _run(tmp_path, drive)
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
        d.pump(2.0)
        d.write(b"\x03")
        d.pump(2.0)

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
        d.pump(2.0)
        d.write(b"2\n")
        d.pump(2.0)
        d.write(b"\x03")
        d.pump(2.0)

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
