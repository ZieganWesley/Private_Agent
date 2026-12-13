"""Focused tests for state helpers on directory picker and menu surfaces."""

from __future__ import annotations

import io
import tempfile
from pathlib import Path

from rich.console import Console

from ui.directory_picker import picker_panel
from ui.menu import menu_panel
from ui.states import empty_state


def _render(renderable, width: int = 80) -> str:
    buffer = io.StringIO()
    Console(file=buffer, width=width, no_color=True).print(renderable)
    return buffer.getvalue()


def test_menu_panel_empty_renders_empty_state():
    rendered = _render(menu_panel("Pick", []))
    assert "Empty" in rendered
    assert "No options." in rendered


def test_directory_picker_empty_renders_empty_state():
    with tempfile.TemporaryDirectory() as tmp:
        panel = picker_panel(Path(tmp), [], title="Choose folder")
        rendered = _render(panel)
    assert "Empty" in rendered
    assert "No visible subdirectories." in rendered