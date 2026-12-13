"""Reusable loading, empty, and error states for terminal surfaces.

Terminal UI code used to leave a blank pane or a bare spinner when a list had
no items, when data was still loading, or when a request failed.  These helpers
give every surface one shared shape for those three states so the copy, border
colour and spacing stay consistent.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from rich.console import Console, Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .console import resolve_style
from .markup import sanitize_terminal_text


def _clean(value: Any) -> str:
    if value is None:
        return ""
    return sanitize_terminal_text(str(value))


def _clean_many(values: Sequence[Any] | None) -> tuple[str, ...]:
    result: list[str] = []
    for value in values or ():
        text = _clean(value)
        if text:
            result.append(text)
    return tuple(result)


@dataclass
class UIState:
    """A small, immutable description of one UI state."""

    kind: str = "empty"
    message: str = ""
    title: str | None = None
    detail: str | None = None
    hint: str | None = None
    hints: Sequence[str] = field(default_factory=tuple)
    reference_id: str | None = None
    model_name: str | None = None
    error_type: str | None = None

    def __post_init__(self) -> None:
        self.kind = str(self.kind).strip().lower() or "empty"
        self.message = _clean(self.message)
        self.title = _clean(self.title) if self.title is not None else None
        self.detail = _clean(self.detail) if self.detail is not None else None
        self.hint = _clean(self.hint) if self.hint is not None else None
        self.hints = _clean_many(self.hints)
        self.reference_id = _clean(self.reference_id) if self.reference_id else None
        self.model_name = _clean(self.model_name) if self.model_name else None
        self.error_type = _clean(self.error_type) if self.error_type else None

    @property
    def resolved_title(self) -> str:
        if self.title:
            return self.title
        return {
            "loading": "Loading",
            "empty": "Empty",
            "error": "Error",
        }.get(self.kind, self.kind.title() or "State")

    @property
    def border_token(self) -> str:
        return {
            "loading": "border",
            "empty": "border",
            "error": "border.error",
        }.get(self.kind, "border")

    @property
    def title_token(self) -> str:
        return {
            "loading": "accent",
            "empty": "muted",
            "error": "error",
        }.get(self.kind, "accent")

    @property
    def message_token(self) -> str:
        return {
            "loading": "value",
            "empty": "muted",
            "error": "value",
        }.get(self.kind, "value")

    def render(self) -> Panel:
        blocks: list[Any] = []
        if self.kind == "error":
            details: list[tuple[str, str]] = []
            if self.reference_id:
                details.append(("reference", self.reference_id))
            if self.model_name:
                details.append(("model", self.model_name))
            if self.error_type:
                details.append(("error", self.error_type))
            if details:
                table = Table.grid(padding=(0, 1))
                table.add_column(
                    style=resolve_style("muted"), justify="right", no_wrap=True
                )
                table.add_column(style=resolve_style("value"), overflow="fold")
                for key, value in details:
                    table.add_row(key, value)
                blocks.append(table)
        if self.message:
            blocks.append(Text(self.message, style=resolve_style(self.message_token)))
        if self.detail:
            blocks.append(Text(self.detail, style=resolve_style("muted")))
        for hint in self.hints:
            blocks.append(Text(hint, style=resolve_style("muted")))
        if self.hint:
            blocks.append(Text(self.hint, style=resolve_style("muted")))
        if not blocks:
            blocks.append(Text(self.resolved_title, style=resolve_style("muted")))
        glyph = {"loading": "…", "empty": "∅", "error": "✗"}.get(self.kind, "•")
        return Panel(
            Group(*blocks),
            title=Text(
                f"{glyph} {self.resolved_title}",
                style=resolve_style(self.title_token),
            ),
            border_style=resolve_style(self.border_token),
            padding=(0, 1),
        )

    def __rich_console__(self, console: Console, options: Any):
        yield self.render()


def _make(kind: str, *args: Any, **kwargs: Any) -> UIState:
    kwargs = dict(kwargs)
    if args:
        if "message" not in kwargs:
            kwargs["message"] = args[0]
            args = args[1:]
        if args and "detail" not in kwargs:
            kwargs["detail"] = args[0]
            args = args[1:]
    kwargs["kind"] = kind
    return UIState(**kwargs)


def loading_state(*args: Any, **kwargs: Any) -> UIState:
    return _make("loading", *args, **kwargs)


def empty_state(*args: Any, **kwargs: Any) -> UIState:
    return _make("empty", *args, **kwargs)


def error_state(*args: Any, **kwargs: Any) -> UIState:
    return _make("error", *args, **kwargs)


# Class-style aliases (construct the same renderable).
def LoadingState(*a, **k):
    return _make("loading", *a, **k)


def EmptyState(*a, **k):
    return _make("empty", *a, **k)


def ErrorState(*a, **k):
    return _make("error", *a, **k)


# Panel-style and verb-style aliases.
loading_panel = loading_state
empty_panel = empty_state
error_panel = error_state
render_loading = loading_state
render_empty = empty_state
render_error = error_state
loading = loading_state
empty = empty_state
error = error_state
loading_view = loading_state
empty_view = empty_state
error_view = error_state


def state_view(*a, **k):
    return _make(k.get("kind", "empty"), *a, **k)


__all__ = [
    "UIState",
    "LoadingState",
    "EmptyState",
    "ErrorState",
    "loading_state",
    "empty_state",
    "error_state",
    "loading_panel",
    "empty_panel",
    "error_panel",
    "render_loading",
    "render_empty",
    "render_error",
    "loading",
    "empty",
    "error",
    "loading_view",
    "empty_view",
    "error_view",
    "state_view",
]
