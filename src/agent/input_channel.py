"""One stdin owner for the session and a background steering reader.

The interactive prompt owns stdin between turns.  During a turn this channel
reads lines in a daemon thread and pushes them to the controller.  Permission
prompts call :meth:`pause` and :meth:`resume` so they never compete for input.
Non-TTY sessions are inert unless a line reader is supplied explicitly.
"""

from __future__ import annotations

import os
import select
import sys
import threading
from collections.abc import Callable
from typing import Protocol, runtime_checkable

from ui.power_profile import POWER_MANAGER

from .turn_control import TurnController


@runtime_checkable
class SteeringInput(Protocol):
    """Minimal contract for a steering input surface (e.g. ChatScreenUI).

    The channel only reads live lines through the pane: submitting, pausing
    and resuming steering are its own methods, not the pane's.
    """

    input_buffer: str

    def read_live_line(
        self,
        *,
        should_stop: Callable[[], bool] | None = None,
        is_paused: Callable[[], bool] | None = None,
    ) -> str | None: ...


class InputChannel:
    """Read steering lines while a turn is active."""

    def __init__(
        self,
        controller: TurnController,
        *,
        read_line: Callable[[], str] | None = None,
        is_tty: bool | None = None,
        enabled: bool = True,
        session_ui: object | None = None,
        screen: SteeringInput | None = None,
    ):
        self.controller = controller
        self._session_ui = session_ui
        self._screen: SteeringInput | None = screen
        self._read_line = read_line
        self._is_tty = sys.stdin.isatty() if is_tty is None else bool(is_tty)
        self._fd = self._stdin_fd() if read_line is None and screen is None else None
        self._enabled = (
            enabled
            and self._is_tty
            and (read_line is not None or self._fd is not None or screen is not None)
        )
        self._paused = threading.Event()
        self._stop = threading.Event()
        # Set while the reader is not holding stdin, so a permission prompt
        # can wait for raw mode to be released before it reads.
        self._paused_ack = threading.Event()
        self._paused_ack.set()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None

    @staticmethod
    def _stdin_fd() -> int | None:
        try:
            fd = sys.stdin.fileno()
        except AttributeError, OSError, ValueError:
            return None
        return fd if isinstance(fd, int) and fd >= 0 else None

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def start(self) -> None:
        if not self._enabled or self.running:
            return
        self._stop.clear()
        self._paused.clear()
        self._wake.clear()
        POWER_MANAGER.set_module_active("steering", True)
        if self._screen is not None:
            self._paused_ack.clear()
            target = self._run_screen
            begin = getattr(self._screen, "begin_live_input", None)
            if callable(begin):
                begin(self._live_hint())
        else:
            target = self._run_fd if self._fd is not None else self._run
        self._thread = threading.Thread(
            target=target,
            name="private-agent-steering",
            daemon=True,
        )
        self._thread.start()

    @staticmethod
    def _live_hint() -> str:
        """Describe the controls the pane accepts while the turn runs."""
        from .commands.mission_runtime import active_mission_controls_hint

        mission_hint = active_mission_controls_hint()
        if mission_hint:
            return f"Mission running · {mission_hint} · Enter steers"
        return "Enter steers the turn · /stop cancels · Tab completes"

    def _run_screen(self) -> None:
        """Read steering lines through the chat pane while the turn runs."""
        screen = self._screen
        assert screen is not None
        try:
            while not self._stop.is_set():
                if self._paused.is_set():
                    self._paused_ack.set()
                    self._wake.clear()
                    if self._paused.is_set() and not self._stop.is_set():
                        self._wake.wait(
                            timeout=max(0.25, POWER_MANAGER.pause_poll_interval())
                        )
                    continue
                try:
                    line = screen.read_live_line(
                        should_stop=self._stop.is_set,
                        is_paused=self._paused.is_set,
                    )
                except EOFError, OSError, ValueError:
                    break
                # read_live_line restores the terminal before it returns on a
                # pause, so the permission prompt may take stdin from here.
                self._paused_ack.set()
                if self._stop.is_set():
                    break
                if line:
                    self.submit(line)
                elif not self._paused.is_set():
                    self._wake.wait(timeout=0.05)
        finally:
            POWER_MANAGER.set_module_active("steering", False)
            self._thread = None

    def _run(self) -> None:
        assert self._read_line is not None
        while not self._stop.is_set():
            try:
                line = self._read_line()
            except EOFError, OSError, ValueError:
                break
            if line == "":
                break
            if self._paused.is_set():
                continue
            self.submit(line)

    def _run_fd(self) -> None:
        """Read stdin only when ready, so stop never leaves a blocked reader."""
        assert self._fd is not None
        buffer = b""
        while not self._stop.is_set():
            try:
                ready, _, _ = select.select([self._fd], [], [], 0.05)
            except OSError, ValueError:
                break
            if self._stop.is_set():
                break
            if not ready:
                continue
            try:
                chunk = os.read(self._fd, 4096)
            except OSError, ValueError:
                break
            if not chunk:
                break
            buffer += chunk
            while b"\n" in buffer:
                raw, buffer = buffer.split(b"\n", 1)
                line = raw.decode("utf-8", "replace").rstrip("\r")
                if not self._paused.is_set():
                    self.submit(line)
        self._thread = None

    def pause(self) -> None:
        self._paused.set()
        if self._screen is not None:
            self._paused_ack.wait(timeout=0.3)

    def resume(self) -> None:
        self._paused.clear()
        self._wake.set()

    def console_input(self, prompt: str = "") -> str:
        """Ask a blocking console question while the reader releases stdin."""
        from ui.console import console as _console

        self.pause()
        try:
            return _console.input(prompt)
        finally:
            self.resume()

    def submit(self, text: str) -> None:
        """Parse one line and route it to the controller."""
        cleaned = str(text or "").strip()
        if not cleaned:
            return
        lowered = cleaned.lower()
        command, _, argument = (
            lowered[1:].partition(" ") if lowered.startswith("/") else ("", "", "")
        )
        if command in {"expand", "last"}:
            from . import tool_display as _tool_display

            _tool_display.display_expanded_tool_result(
                cleaned, session_ui=self._session_ui
            )
            return
        if command in {"pause", "resume", "stop", "steer"}:
            from .commands.mission_runtime import control_active_mission

            live_argument = cleaned[1:].partition(" ")[2].strip()
            controlled = control_active_mission(
                command,
                live_argument,
                turn_control=self.controller,
                session_ui=self._session_ui,
            )
            if command == "pause":
                if not controlled:
                    self._notice("No active mission to pause.")
                return
            if command == "resume":
                if not controlled:
                    self._notice("No active mission to resume.")
                return
            if command == "stop":
                self.controller.request_stop()
                return
            if live_argument:
                self.controller.queue_message(live_argument, mode="interrupt")
            return
        self.controller.queue_message(cleaned, mode="queue", source="input")

    def _notice(self, text: str) -> None:
        if self._session_ui is not None and hasattr(self._session_ui, "print"):
            self._session_ui.print(f"[info][Mission][/info] {text}")

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        POWER_MANAGER.set_module_active("steering", False)
        self._paused.clear()
        thread = self._thread
        if (
            thread is not None
            and thread.is_alive()
            and thread is not threading.current_thread()
        ):
            thread.join(timeout=1.0)
        self._thread = None
        if self._screen is not None:
            end = getattr(self._screen, "end_live_input", None)
            if callable(end):
                end()


__all__ = ["InputChannel"]
