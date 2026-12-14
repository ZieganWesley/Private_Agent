"""Recent-session table and selection for the configuration flow."""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
from typing import Any

from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .console import resolve_style
from .markup import sanitize_terminal_text
from .states import empty_state


@dataclass(frozen=True)
class RecentSession:
    """One row in the recent-sessions table."""

    session_id: str
    timestamp: str
    model: str
    messages: int
    focus: str


def _latest_focus(memory: Any, session_id: str) -> str:
    """Return the latest human request, trimmed for the table."""
    with contextlib.suppress(Exception):
        history = memory.get_history(session_id, limit=20)
        for message in reversed(history):
            role = getattr(message, "type", "")
            if role not in {"human", "user"}:
                continue
            text = " ".join(str(getattr(message, "content", "")).split())
            if text:
                return text[:72] + ("…" if len(text) > 72 else "")
    return "—"


def recent_sessions(memory: Any, *, limit: int = 8) -> list[RecentSession]:
    """Read recent session metadata and enrich it from stored provider records."""
    with contextlib.suppress(Exception):
        rows = memory.list_sessions_with_metadata(limit=limit)
        sessions: list[RecentSession] = []
        for row in rows:
            session_id = str(row.get("session_id") or "")
            if not session_id:
                continue
            model = "—"
            with contextlib.suppress(Exception):
                record = memory.get_session_provider(session_id)
                if record is not None and getattr(record, "model", None):
                    model = str(record.model)
            sessions.append(
                RecentSession(
                    session_id=session_id,
                    timestamp=str(row.get("last_at") or "unknown"),
                    model=model,
                    messages=int(row.get("messages") or 0),
                    focus=_latest_focus(memory, session_id),
                )
            )
        return sessions
    return []


def recent_sessions_table(sessions: list[RecentSession]) -> Any:
    """Render numbered sessions with column headers matching PROD_UI."""
    table = Table(
        show_header=True,
        header_style=resolve_style("accent"),
        box=None,
        padding=(0, 1),
        expand=True,
    )
    table.add_column(
        "#", style=resolve_style("key"), width=10, justify="right", no_wrap=True
    )
    table.add_column("Session ID", style=resolve_style("accent"))
    table.add_column("When", style=resolve_style("muted"))
    table.add_column("Model", style=resolve_style("value"))
    table.add_column(
        "Msgs", justify="right", style=resolve_style("value"), no_wrap=True
    )
    table.add_column("Focus", style=resolve_style("muted"))

    if not sessions:
        return empty_state("No saved sessions yet.")
    for index, session in enumerate(sessions, 1):
        tag = "[1] latest" if index == 1 else f"[{index}]"
        short_id = (
            session.session_id
            if len(session.session_id) <= 22
            else session.session_id[:18] + "…"
        )
        table.add_row(
            Text(tag),
            Text(short_id),
            Text(session.timestamp),
            Text(sanitize_terminal_text(session.model)),
            Text(str(session.messages)),
            Text(sanitize_terminal_text(session.focus)),
        )
    return Panel(
        table,
        title=Text("Recent Sessions", style="bold"),
        subtitle=Text(
            "y or 1 = resume latest · 2..N = resume older session · n = start new",
            style=resolve_style("muted"),
        ),
        border_style=resolve_style("border"),
        padding=(0, 1),
        expand=True,
    )


def select_recent_session(
    console: Any,
    sessions: list[RecentSession],
    *,
    input_fn: Any = None,
) -> str | None:
    """Display the table and return a session id, or ``None`` for a new one."""
    if not sessions:
        return None
    console.print(recent_sessions_table(sessions))
    ask = input_fn if input_fn is not None else console.input
    while True:
        try:
            answer = (
                str(
                    ask(
                        f"Resume latest (y), pick session # (1-{len(sessions)}), "
                        "or start new (n)? "
                    )
                )
                .strip()
                .lower()
            )
        except EOFError:
            return None
        if answer in {"y", "yes"}:
            return sessions[0].session_id
        if answer in {"", "n", "no", "q", "quit"}:
            return None
        if answer.isascii() and answer.isdigit() and 1 <= int(answer) <= len(sessions):
            return sessions[int(answer) - 1].session_id
        console.print(
            Text(
                f"Enter 'y', 'n', or a number from 1 to {len(sessions)}.",
                style=resolve_style("warning"),
            )
        )


__all__ = [
    "RecentSession",
    "recent_sessions",
    "recent_sessions_table",
    "select_recent_session",
]
