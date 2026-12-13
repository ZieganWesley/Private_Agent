"""PTY proof that the input pane stays live while an agentic turn runs.

These tests drive the real full-screen app: they type into the pane during a
slow model call, complete ``/`` commands and ``@`` paths with Tab, and send
every live control, then read the resulting screen and request log.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest
from pty_cli import (
    LIVE_MARKER,
    PROMPT_MARKER,
    ansi_screen,
    plain_text,
    run_cli_in_pty,
)

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="PTY tests require a POSIX terminal"
)


def _live_run(
    tmp_path: Path,
    replies,
    *,
    slow_turns: int = 1,
    slow_seconds: float = 5.0,
    extra_env: dict[str, str] | None = None,
) -> tuple[str, float]:
    """Run the CLI with a slow fake model and a reusable live-input script."""
    workspace = tmp_path / "workspace"
    workspace.mkdir(exist_ok=True)
    (workspace / "notes.md").write_text("workspace notes\n", encoding="utf-8")
    environment = {
        "PA_REAL_PROMPT": "1",
        "PA_PTY_LIVE": "1",
        "PA_PTY_PROMPTS": str(tmp_path / "requests.log"),
        "PA_PTY_SLOW_TURN": str(slow_seconds),
        "PA_PTY_SLOW_TURNS": str(slow_turns),
        "PA_PTY_SLOW_DONE": str(tmp_path / "slow-turn-done.log"),
    }
    environment.update(extra_env or {})
    started = time.monotonic()
    raw, _raw_bytes = run_cli_in_pty(
        tmp_path,
        replies=replies,
        extra_env=environment,
        script_dir=tmp_path,
    )
    return raw, time.monotonic() - started


def _requests(tmp_path: Path) -> list[str]:
    log = tmp_path / "requests.log"
    if not log.exists():
        return []
    return [
        part.strip() for part in log.read_text(encoding="utf-8").split("<<<REQUEST>>>")
    ]


def _frame(tmp_path: Path, name: str) -> str:
    return ansi_screen((tmp_path / name).read_text(encoding="utf-8", errors="replace"))


def _slow_turn_finished(tmp_path: Path) -> bool:
    """True only when a fake slow model call ran all the way to the end."""
    log = tmp_path / "slow-turn-done.log"
    return log.exists() and bool(log.read_text(encoding="utf-8").strip())


def test_pty_live_input_accepts_typing_completion_and_steering(tmp_path):
    def type_complete_and_steer(driver):
        driver.write(b"/do")
        assert driver.wait_for("You › /do")
        driver.snapshot("typed-command.raw")
        driver.write(b"\t")
        assert driver.wait_for("/doctor")
        driver.snapshot("completed-command.raw")
        driver.write(b"\x15@not")
        assert driver.wait_for("@not")
        driver.snapshot("typed-file.raw")
        driver.write(b"\t")
        assert driver.wait_for("@notes.md")
        driver.snapshot("completed-file.raw")
        driver.write(b"\x15/steer steer-live-payload")
        assert driver.wait_for("/steer steer-live-payload")
        driver.snapshot("steer-typed.raw")
        driver.write(b"\r")

    raw, _elapsed = _live_run(
        tmp_path,
        (
            (PROMPT_MARKER, b"run the slow probe\r"),
            (LIVE_MARKER, type_complete_and_steer),
            (PROMPT_MARKER, b"exit\r"),
        ),
    )

    # The pane is live and editable during the slow model call.
    typed = _frame(tmp_path, "typed-command.raw")
    assert "You › /do" in typed, typed
    assert "Enter steers the turn" in typed, typed
    # Tab completed the unique slash command in place.
    completed = _frame(tmp_path, "completed-command.raw")
    assert "/doctor" in completed, completed
    file_typed = _frame(tmp_path, "typed-file.raw")
    assert "@not" in file_typed, file_typed
    completed_file = _frame(tmp_path, "completed-file.raw")
    assert "@notes.md" in completed_file, completed_file
    steer_typed = _frame(tmp_path, "steer-typed.raw")
    assert "/steer steer-live-payload" in steer_typed, steer_typed

    # Typed steering text became the next request instead of being dropped.
    requests = _requests(tmp_path)
    assert len(requests) >= 2, requests
    assert "run the slow probe" in requests[0], requests
    assert any("steer-live-payload" in request for request in requests[1:]), requests
    assert "Goodbye." in plain_text(raw)


def test_pty_ctrl_c_stops_the_running_turn_without_leaving(tmp_path):
    def interrupt(driver):
        assert driver.wait_for("Enter steers the turn")
        driver.snapshot("before-interrupt.raw")
        driver.write(b"\x03")

    raw, elapsed = _live_run(
        tmp_path,
        (
            (PROMPT_MARKER, b"start the long probe\r"),
            (LIVE_MARKER, interrupt),
            (PROMPT_MARKER, b"exit\r"),
        ),
        slow_seconds=20.0,
    )

    live_frame = _frame(tmp_path, "before-interrupt.raw")
    assert "You ›" in live_frame, live_frame
    assert "Enter steers the turn" in live_frame, live_frame
    plain = plain_text(raw)
    assert "Goodbye." in plain, plain
    # The slow call never reached its end, so the turn was cancelled. This is a
    # fact about the run, not a wall-clock guess, so a slow runner cannot flip
    # it. The time bound only catches a turn that hangs after the cancel.
    assert not _slow_turn_finished(tmp_path), (
        "the slow turn ran to the end instead of being cancelled"
    )
    assert elapsed < 20.0, f"the turn was not cancelled: {elapsed:.1f}s"


def test_pty_typed_stop_cancels_the_turn_and_keeps_the_session(tmp_path):
    def stop(driver):
        driver.pump(0.4)
        driver.write(b"/stop\r")

    raw, elapsed = _live_run(
        tmp_path,
        (
            (PROMPT_MARKER, b"start another long probe\r"),
            (LIVE_MARKER, stop),
            (PROMPT_MARKER, b"exit\r"),
        ),
        slow_seconds=20.0,
    )

    plain = plain_text(raw)
    assert "Goodbye." in plain, plain
    assert not _slow_turn_finished(tmp_path), (
        "/stop let the slow turn run to the end instead of cancelling it"
    )
    assert elapsed < 20.0, f"/stop did not cancel the turn: {elapsed:.1f}s"


def test_pty_pause_and_resume_a_running_mission(tmp_path):
    def pause(driver):
        driver.pump(0.4)
        driver.write(b"/pause\r")

    raw, _elapsed = _live_run(
        tmp_path,
        (
            (PROMPT_MARKER, b"/mission start keep the workspace notes tidy\r"),
            (LIVE_MARKER, pause),
            (PROMPT_MARKER, b"/resume\r"),
            (PROMPT_MARKER, b"exit\r"),
        ),
        slow_seconds=8.0,
    )

    plain = plain_text(raw)
    assert "Mission paused" in plain, plain
    assert "Mission resumed" in plain, plain
    assert "Mission stopped" not in plain, plain
    assert "Goodbye." in plain, plain
