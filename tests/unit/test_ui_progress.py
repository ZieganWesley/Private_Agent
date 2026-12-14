"""Focused tests for the shared progress-bar style."""

from __future__ import annotations

import io

from rich.console import Console

from ui import progress_bar, progress_text
from ui.progress import bars_supported


def _render(renderable, width: int = 80) -> str:
    buffer = io.StringIO()
    Console(file=buffer, width=width, no_color=True, color_system=None).print(
        renderable
    )
    return buffer.getvalue()


def test_progress_text_matches_context_gauge():
    assert progress_text(0, 100, width=10) == "\u25b0" * 0 + "\u25b1" * 10 + " 0%"
    assert progress_text(50, 100, width=10) == "\u25b0" * 5 + "\u25b1" * 5 + " 50%"
    assert progress_text(100, 100, width=10) == "\u25b0" * 10 + "\u25b1" * 0 + " 100%"


def test_progress_text_accessible_mode():
    assert progress_text(3, 10, width=4, accessible=True) == "3/10 (30%)"


def test_progress_text_empty_limit():
    assert progress_text(10, 0, width=10) == ""


def test_progress_bar_clamps():
    bar = progress_bar(50, 10)
    assert bar.total == 10
    assert bar.completed == 10
    empty = progress_bar(-5, 10)
    assert empty.completed == 0
    assert progress_bar(1, 0).total == 1


def test_bars_supported():
    assert bars_supported(Console(file=io.StringIO(), color_system="truecolor"))
    assert not bars_supported(Console(file=io.StringIO(), color_system=None))
    assert not bars_supported(None)


def test_canonical_module_exports_clear_all():
    import ui.progress as progress_module

    assert progress_module.__all__
    assert len(progress_module.__all__) == len(set(progress_module.__all__))
    for name in progress_module.__all__:
        assert hasattr(progress_module, name)
