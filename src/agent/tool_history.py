"""Persist executed tool calls to SQLite for audit and follow-up turns."""

from __future__ import annotations

import json
import logging
import sqlite3
from typing import Any

from config import TOOL_RESULT_PREVIEW_CHARS
from utils.run_logging import RUN_LOGGER, log_event


def summarize_tool_result(result: str, *, limit: int | None = None) -> str:
    """Bound a tool result and state clearly when it was cut."""
    cap = TOOL_RESULT_PREVIEW_CHARS if limit is None else max(1, int(limit))
    text = str(result or "").strip()
    if len(text) <= cap:
        return text
    return f"{text[:cap]}\n[truncated: showing {cap} of {len(text)} characters]"


_DENIED_MARKERS = (
    "denied by permission rule",
    "was declined",
    "not authorized",
    "requires interactive approval",
    "permission was not granted",
    "approval and was not run",
    "not approved",
)
_BLOCKED_MARKERS = (
    "blocked by hook",
    "execution blocked",
    "outside the active workspace",
    "access denied outside workspace",
    "was not run because",
)


def tool_call_status(result: str, *, ok: bool = True) -> str:
    """Classify a tool result so denials and sandbox blocks stay visible."""
    text = str(result or "").casefold()
    if any(marker in text for marker in _DENIED_MARKERS):
        return "denied"
    if any(marker in text for marker in _BLOCKED_MARKERS):
        return "blocked"
    return "ok" if ok else "error"


def record_tool_call(
    *,
    memory: Any,
    session_id: str | None,
    turn_id: str | None,
    tool_name: str,
    arguments: Any,
    result: str,
    ok: bool = True,
) -> None:
    """Store one tool call; a storage failure never fails the tool call."""
    if memory is None or not session_id:
        return
    status = tool_call_status(result, ok=ok)
    try:
        payload = json.dumps(arguments, ensure_ascii=False, sort_keys=True, default=str)
    except TypeError, ValueError:
        payload = str(arguments)
    try:
        memory.save_tool_call(
            session_id,
            turn_id,
            str(tool_name or "unknown"),
            payload,
            summarize_tool_result(result),
            ok=ok,
            status=status,
        )
    except (sqlite3.Error, ValueError, OSError) as exc:
        log_event(
            RUN_LOGGER,
            "tool.record_failed",
            level=logging.WARNING,
            error_type=type(exc).__name__,
        )
        return
    if status in {"denied", "blocked"}:
        log_event(
            RUN_LOGGER,
            f"tool.{status}",
            level=logging.WARNING,
            tool=str(tool_name or "unknown"),
            status=status,
        )


__all__ = [
    "record_tool_call",
    "summarize_tool_result",
    "tool_call_status",
]
