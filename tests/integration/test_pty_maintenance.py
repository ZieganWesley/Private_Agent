"""PTY end-to-end tests for /maintenance inside the chat session.

The maintenance menu runs inside the persistent chat surface, so it must
answer through the pane's own reader and come back to the same chat when it
is closed or cancelled.  A raw ``console.input`` prompt painted outside the
live frame, never received the pane's keys and left escape-sequence debris
on the next repaint.
"""

from __future__ import annotations

import re
import sys

import pytest
from pty_cli import PROMPT_MARKER, ansi_screen, run_cli_in_pty

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="PTY tests require a POSIX terminal"
)

CONFIG_MARKERS = (
    "Private Agent Setup",
    "Configuration Complete",
    "Enter chat window now?",
    "Select RAG Documents Directory",
    "Select Workspace Directory",
)


def _frame(path) -> str:
    return ansi_screen(path.read_text(encoding="utf-8", errors="replace"))


def _snapshot_then(name: str, answer: bytes):
    """Reply that first records the frame that asked the question."""

    def reply(driver):
        driver.snapshot(name)
        driver.write(answer + b"\r")

    return reply


def _run_into_chat(tmp_path, replies):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    return run_cli_in_pty(
        tmp_path,
        width=100,
        cwd=run_dir,
        replies=(
            (b"Select a number", b"c\r"),
            (b"Select a number", b"s\r"),
            (b"Enter chat window now?", b"y\r"),
            *replies,
        ),
        # PA_PTY_LIVE makes ordinary chat turns answer with visible text
        # instead of touching a real model.
        extra_env={"PA_PTY_REAL_SETUP": "1", "PA_PTY_LIVE": "1"},
        reply_delay=0.2,
        deadline_seconds=90,
        script_dir=tmp_path,
    )


MAINTENANCE = PROMPT_MARKER


def test_maintenance_menu_runs_inside_the_chat_pane_and_returns(tmp_path):
    # Every entry fires only once the pane's next question is on screen, so
    # the menu, its answers and the chat prompts never race a running turn.
    raw, _ = _run_into_chat(
        tmp_path,
        replies=(
            (MAINTENANCE, _snapshot_then("chat-prompt.raw", b"/maintenance")),
            (MAINTENANCE, _snapshot_then("maintenance.raw", b"list")),
            (MAINTENANCE, _snapshot_then("maintenance-list.raw", b"done")),
            (
                MAINTENANCE,
                _snapshot_then("maintenance-done.raw", b"hello after maintenance"),
            ),
            (MAINTENANCE, _snapshot_then("maintenance-prompt1.raw", b"second prompt")),
            (MAINTENANCE, _snapshot_then("maintenance-prompt2.raw", b"exit")),
        ),
    )
    maintenance = _frame(tmp_path / "maintenance.raw")
    listed = _frame(tmp_path / "maintenance-list.raw")
    returned = _frame(tmp_path / "maintenance-done.raw")
    prompt1 = _frame(tmp_path / "maintenance-prompt1.raw")
    prompt2 = _frame(tmp_path / "maintenance-prompt2.raw")

    # The menu and its question are part of the chat transcript, not a raw
    # prompt painted below the live frame.
    assert "Commands: list, view" in maintenance, maintenance
    assert "ask <ID> <question>" in maintenance, maintenance
    assert "[Memory maintenance]" in maintenance, maintenance
    assert "Maintenance :" in maintenance, maintenance
    assert maintenance.count("── Conversation ──") == 1, maintenance
    assert maintenance.count("Live Status Ribbon") == 1, maintenance

    # Answering an option works and its output lands in the transcript.
    assert "No episodic summaries are stored." in listed, listed
    assert listed.count("Memory maintenance") >= 1, listed

    # "done" returns to the same healthy chat frame: one surface, an intact
    # ribbon (no leftover SGR debris) and no configuration page.
    assert returned.count("── Conversation ──") == 1, returned
    assert returned.count("Live Status Ribbon") == 1, returned
    assert "│ [Model & Mode]" in returned, returned
    assert "You ›" in returned, returned
    for marker in CONFIG_MARKERS:
        assert marker not in returned, (marker, returned)

    # The chat keeps answering ordinary prompts on the same surface.
    assert "turn 1 evidence" in prompt1, prompt1
    assert prompt1.count("── Conversation ──") == 1, prompt1
    assert "turn 2 evidence" in prompt2, prompt2
    assert prompt2.count("── Conversation ──") == 1, prompt2
    for marker in CONFIG_MARKERS:
        assert marker not in prompt1, (marker, prompt1)

    # The model client (and its log line) is only built after the user
    # confirms entering the chat; its log stays on the configuration page
    # and never appears on the chat page.
    gate = raw.find("Enter chat window now?")
    initialized = raw.find("Initializing local model client")
    assert gate != -1, raw
    assert initialized != -1, raw
    assert initialized > gate, raw
    assert "Initializing local model client" not in returned, returned
    assert "Goodbye." in raw, raw
    assert "Traceback" not in raw, raw
    assert "Unhandled exception" not in raw, raw


def test_cancelling_maintenance_returns_to_the_chat_without_reconfiguring(
    tmp_path,
):
    def cancel(driver):
        driver.snapshot("before-cancel.raw")
        # Ctrl+C at the maintenance question closes it instead of escaping
        # into a fresh session startup.
        driver.write(b"\x03")

    raw, _ = _run_into_chat(
        tmp_path,
        replies=(
            (MAINTENANCE, b"/maintenance\r"),
            (MAINTENANCE, cancel),
            (MAINTENANCE, _snapshot_then("after-cancel.raw", b"hello after cancel")),
            (MAINTENANCE, _snapshot_then("after-cancel-prompt.raw", b"exit")),
        ),
    )
    before = _frame(tmp_path / "before-cancel.raw")
    after = _frame(tmp_path / "after-cancel.raw")
    answered = _frame(tmp_path / "after-cancel-prompt.raw")

    assert "[Memory maintenance]" in before, before
    assert after.count("── Conversation ──") == 1, after
    assert after.count("Live Status Ribbon") == 1, after
    assert "cancelled; back to the chat." in after, after
    assert "│ [Model & Mode]" in after, after
    assert "You ›" in after, after
    for marker in CONFIG_MARKERS:
        assert marker not in after, (marker, after)
    # The chat still answers normal prompts after the cancel.
    assert "turn 1 evidence" in answered, answered
    assert answered.count("── Conversation ──") == 1, answered
    assert "cancelled; back to the chat." in answered, answered
    # The session never restarted configuration after the cancel: each of
    # the four step pages shows the banner once, and the chat started once.
    assert raw.count("Private Agent Setup") == 4, raw
    assert raw.count("Configuration Complete") == 1, raw
    assert raw.count("Enter chat window now?") == 1, raw
    assert re.search(r"Goodbye\.", raw), raw
    assert "Traceback" not in raw, raw
    assert "Unhandled exception" not in raw, raw
