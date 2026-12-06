"""Alternate-screen terminal shell lifecycle for interactive CLI sessions.

Entering the alternate screen once at the start of an interactive session
preserves the user's pre-existing terminal scrollback across the readiness
gate, 4-step configuration flow, directory picker, and ``ChatScreenUI``, and
restores the primary terminal cleanly on exit with zero stale entries.
"""

from __future__ import annotations

import atexit
import contextlib
import sys
import threading
from typing import Any

_LOCK = threading.Lock()
_ACTIVE_SHELLS: list[TerminalShell] = []
_ATEXIT_REGISTERED = False


def terminal_shell_active() -> bool:
    """Return whether a ``TerminalShell`` currently owns the alternate screen."""
    with _LOCK:
        return bool(_ACTIVE_SHELLS)


def _atexit_restore_all() -> None:
    with _LOCK:
        shells = list(_ACTIVE_SHELLS)
    for shell in reversed(shells):
        shell.close()


def _ensure_atexit() -> None:
    global _ATEXIT_REGISTERED
    if not _ATEXIT_REGISTERED:
        atexit.register(_atexit_restore_all)
        _ATEXIT_REGISTERED = True


class TerminalShell:
    """Own the alternate screen buffer for an interactive terminal session."""

    def __init__(self, console: Any, *, enabled: bool = True) -> None:
        self.console = console
        self.enabled = bool(enabled)
        self._entered = False

    def enter(self) -> None:
        if not self.enabled or self._entered:
            return
        _ensure_atexit()
        entered = False
        with contextlib.suppress(AttributeError, OSError, ValueError):
            if hasattr(self.console, "set_alt_screen"):
                entered = bool(self.console.set_alt_screen(True))
        if not entered:
            with contextlib.suppress(OSError, ValueError):
                out = sys.__stdout__ or sys.stdout
                out.write("\x1b[?1049h\x1b[H")
                out.flush()
                entered = True
        if entered:
            self._entered = True
            with _LOCK:
                _ACTIVE_SHELLS.append(self)

    def close(self) -> None:
        if not self._entered:
            return
        self._entered = False
        with _LOCK:
            with contextlib.suppress(ValueError):
                _ACTIVE_SHELLS.remove(self)
        restored = False
        with contextlib.suppress(AttributeError, OSError, ValueError):
            if hasattr(self.console, "set_alt_screen"):
                restored = bool(self.console.set_alt_screen(False))
        if not restored:
            with contextlib.suppress(OSError, ValueError):
                out = sys.__stdout__ or sys.stdout
                out.write("\x1b[?1049l")
                out.flush()
        # Ensure bracketed paste / extended key modes are off, cursor is
        # visible, and SGR attributes are reset on exit.
        with contextlib.suppress(OSError, ValueError):
            out = sys.__stdout__ or sys.stdout
            out.write("\x1b[?2004l\x1b[>4;0m\x1b[<u\x1b[?25h\x1b[0m")
            out.flush()

    def __enter__(self) -> TerminalShell:
        self.enter()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()


__all__ = ["TerminalShell", "terminal_shell_active"]
