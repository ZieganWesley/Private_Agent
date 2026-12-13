"""Prompt helpers for the run-turns phase of an interactive session.

Extracted from ``src/agent/session/session_run_turns.py``. The functions here
ask a question through the active chat pane, or fall back to the console
prompt when no pane is available. The behaviour is unchanged.
"""

from __future__ import annotations

from typing import Any


async def maintenance_prompt(
    prompt: str,
    *,
    session_ui: Any,
    chat_screen: Any,
    input_history: Any,
) -> str:
    """Ask one maintenance question inside the chat pane."""
    import re as _re

    from rich.markup import MarkupError
    from rich.text import Text

    from .. import runtime as _rt

    if chat_screen is None or not hasattr(chat_screen, "read_line"):
        plain_prompt = _re.sub(r"\[/?[^\]]+\]", "", prompt)
        return str(
            await _rt.prompt_user_input(
                _rt.console,
                _rt.SandboxManager.get_root(),
                prompt_message=plain_prompt,
                history=input_history,
                bottom_toolbar=session_ui.ribbon_text(),
            )
        )
    try:
        prompt_renderable = Text.from_markup(prompt)
    except MarkupError:
        prompt_renderable = Text(prompt)
    session_ui.print(prompt_renderable)
    try:
        answer = (await chat_screen.read_line()).strip()
        if answer:
            session_ui.print(Text(f"Maintenance › {answer}", style="dim"))
        return answer
    except _rt.asyncio.CancelledError:
        task = _rt.asyncio.current_task()
        if task is not None:
            while task.cancelling():
                task.uncancel()
        session_ui.print("[info]Maintenance[/info] cancelled; back to the chat.")
        return "done"
    except KeyboardInterrupt, EOFError:
        session_ui.print("[info]Maintenance[/info] cancelled; back to the chat.")
        return "done"
