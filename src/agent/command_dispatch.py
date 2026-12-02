"""Command dispatch helpers for the interactive runtime."""

from __future__ import annotations

import contextlib
from typing import Any


def _run_doctor_command(*, session_ui: Any, non_interactive: bool) -> None:
    """Run doctor diagnostics on the real terminal while the screen is active."""
    from diagnostics.doctor import doctor_interactive
    from ui.chat_screen import active_chat_screen

    screen = active_chat_screen()
    with screen.console_prompt() if screen is not None else contextlib.nullcontext():
        if not non_interactive:
            session_ui._footer.stop()
        try:
            doctor_interactive()
        finally:
            if not non_interactive:
                session_ui._footer.start()
                session_ui._footer.update(session_ui._current_state())
