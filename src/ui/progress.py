"""Shared progress-bar style for terminal status surfaces.

Several surfaces used to draw their own bars: ``ui.state.context_bar`` used
filled/empty gauge glyphs, while ``ui.context_view.budget_bar`` used a Rich
``ProgressBar`` with its own colours.  Both now read the glyph, width and
colour tokens from here so every bar looks the same.
"""

from __future__ import annotations

from typing import Any

from rich.progress_bar import ProgressBar

from .console import resolve_style
from .state import GAUGE_EMPTY, GAUGE_FILLED, _context_use
from .theme import ACCESSIBLE_ENV


def progress_text(
    used: Any,
    total: Any,
    *,
    width: int = 24,
    accessible: bool = False,
    filled: str = GAUGE_FILLED,
    empty: str = GAUGE_EMPTY,
    show_percent: bool = True,
) -> str:
    """Return a shared text progress bar.

    The shape matches the existing context gauge so current callers keep their
    output: filled glyphs, empty glyphs, then a percentage.
    """
    used_value, limit, fraction = _context_use(used, total)
    if limit <= 0:
        return ""
    cells = max(1, int(width))
    filled_cells = min(cells, int(fraction * cells + 0.5))
    percent = used_value / limit * 100
    bar = f"{filled * filled_cells}{empty * (cells - filled_cells)}"
    if accessible:
        return f"{used_value}/{limit} ({percent:.0f}%)"
    if show_percent:
        return f"{bar} {percent:.0f}%"
    return bar


def progress_bar(
    used: Any,
    total: Any,
    *,
    width: int = 24,
    accessible: bool = False,
    overflowed: bool = False,
) -> ProgressBar:
    """Return a shared Rich progress bar.

    ``overflowed`` switches the fill to the warning colour used by the context
    budget view.
    """
    try:
        used_value = int(used or 0)
        total_value = int(total or 0)
    except TypeError, ValueError:
        used_value = total_value = 0
    limit = max(total_value, 1)
    completed = min(max(used_value, 0), limit)
    fill = resolve_style(
        "context.bar.over"
        if overflowed or used_value > total_value
        else "context.bar.fill"
    )
    return ProgressBar(
        total=limit,
        completed=completed,
        width=width,
        style=resolve_style("context.bar.back"),
        complete_style=fill,
        finished_style=fill,
    )


def bars_supported(console: Any) -> bool:
    """Return whether ``console`` should render bars instead of text."""
    import os

    if os.environ.get(ACCESSIBLE_ENV, "").strip().lower() in {"1", "true", "yes", "on"}:
        return False
    if console is None:
        return False
    if getattr(console, "no_color", False):
        return False
    return getattr(console, "color_system", None) is not None


__all__ = ["bars_supported", "progress_bar", "progress_text"]
