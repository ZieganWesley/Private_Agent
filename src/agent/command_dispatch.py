"""Command dispatch helpers for the interactive runtime.

These are the real implementations of the command-dispatch entry points used by
``runtime.py`` / ``turn_executor.py``.  ``interactive.py`` re-exports them for
backwards compatibility with callers and tests that import them from there.
"""

from __future__ import annotations

import contextlib
import os
import pathlib
from typing import Any


def format_conversation_export(chat_history) -> str:
    """Render chat history as Markdown for export."""
    lines = ["# Conversation export", ""]
    for message in chat_history or []:
        role = getattr(message, "type", None) or getattr(message, "role", "message")
        content = getattr(message, "content", "")
        if isinstance(content, list):
            content = " ".join(
                part.get("text", "") if isinstance(part, dict) else str(part)
                for part in content
            )
        lines.append(f"## {str(role).title()}")
        lines.append("")
        lines.append(str(content))
        lines.append("")
    return "\n".join(lines)


def export_conversation(path, chat_history) -> str:
    """Write the conversation to ``path`` and return the path string."""
    destination = pathlib.Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(format_conversation_export(chat_history), encoding="utf-8")
    return str(destination)


def handle_session_command(
    user_input, chat_history, context_summary, last_user_request, sandbox_root, console
):
    """Handle /new, /retry and /export session commands.

    Returns ``(handled, continue_loop, user_input, chat_history,
    context_summary, last_user_request)``.
    """
    command = (user_input or "").lower()
    if command == "/new":
        console.print("[info][Command][/info] Started a new conversation.")
        return True, True, user_input, [], "", last_user_request
    if command == "/retry":
        if last_user_request:
            console.print("[info][Command][/info] Retrying previous request.")
            return (
                True,
                False,
                last_user_request,
                chat_history,
                context_summary,
                last_user_request,
            )
        console.print("[info][Command][/info] No previous request to retry.")
        return True, True, user_input, chat_history, context_summary, last_user_request
    if command.startswith("/export"):
        try:
            saved = export_conversation(
                os.path.join(str(sandbox_root), "conversation_export.md"), chat_history
            )
            console.print(f"[info][Command][/info] Exported conversation to {saved}")
        except (OSError, ValueError) as exc:
            console.print(f"[error][Command][/error] Export failed: {exc}")
        return True, True, user_input, chat_history, context_summary, last_user_request
    return False, False, user_input, chat_history, context_summary, last_user_request


def handle_scroll_command(command: str, *, chat_screen: Any, session_ui: Any) -> bool:
    """Handle /up, /down, /top and /bottom when a live screen exists."""
    name = command.strip().lower()
    if name not in {"/up", "/down", "/top", "/bottom"}:
        return False
    if chat_screen is None:
        session_ui.print(
            "[info][Scroll][/info] The live conversation is "
            "available only in the full-screen chat."
        )
        return True
    if name == "/top":
        chat_screen.scroll_to_top()
    elif name == "/bottom":
        chat_screen.scroll_to_bottom()
    elif name == "/up":
        if hasattr(chat_screen, "scroll_lines"):
            chat_screen.scroll_lines(4)
        else:
            chat_screen.scroll_by(1)
    else:
        if hasattr(chat_screen, "scroll_lines"):
            chat_screen.scroll_lines(-4)
        else:
            chat_screen.scroll_by(-1)
    return True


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


# Backwards-compatible aliases (used by callers/tests that patch either target).
dispatch_session_command = handle_session_command
dispatch_scroll_command = handle_scroll_command
dispatch_doctor_command = _run_doctor_command
