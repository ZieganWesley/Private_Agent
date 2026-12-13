"""Focused tests for state helpers on directory picker and menu surfaces."""

from __future__ import annotations

import io
import tempfile
from pathlib import Path

from rich.console import Console

from ui.directory_picker import _ensure_target, picker_panel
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
    assert "Pick" in rendered


def test_directory_picker_empty_renders_empty_state():
    with tempfile.TemporaryDirectory() as tmp:
        panel = picker_panel(Path(tmp), [], title="Choose folder")
        rendered = _render(panel)
    assert "Empty" in rendered
    assert "No visible subdirectories." in rendered
    assert "Choose folder" in rendered


def test_directory_picker_create_failure_renders_error_state():
    from pathlib import Path

    buffer = io.StringIO()
    console = Console(file=buffer, width=80, no_color=True)
    result = _ensure_target(
        console, Path("/etc/hostname/child_xyz"), lambda _q: "y"
    )
    rendered = buffer.getvalue()
    assert result is None
    assert "Error" in rendered
    assert "Failed to create directory" in rendered