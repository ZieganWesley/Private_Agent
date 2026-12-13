"""Focused tests for the shared loading, empty and error UI states."""

from __future__ import annotations

import io

from rich.console import Console

from ui import (
    EmptyState,
    ErrorState,
    LoadingState,
    empty_state,
    error_state,
    loading_state,
)
from ui.states import UIState


def _render(renderable, width: int = 80) -> str:
    buffer = io.StringIO()
    Console(file=buffer, width=width, no_color=True).print(renderable)
    return buffer.getvalue()


def test_loading_state_renders_message():
    rendered = _render(loading_state("Loading models..."))
    assert "Loading" in rendered
    assert "Loading models..." in rendered


def test_empty_state_renders_message():
    rendered = _render(empty_state("No saved sessions yet."))
    assert "Empty" in rendered
    assert "No saved sessions yet." in rendered


def test_error_state_renders_details():
    rendered = _render(
        error_state(
            "The request did not complete.",
            reference_id="deadbeef",
            model_name="local-model",
            error_type="RuntimeError",
            hints=("`/retry` resends the previous request.",),
        )
    )
    assert "Error" in rendered
    assert "deadbeef" in rendered
    assert "local-model" in rendered
    assert "RuntimeError" in rendered
    assert "/retry" in rendered
    assert "The request did not complete." in rendered


def test_state_classes_are_renderable():
    for factory in (LoadingState, EmptyState, ErrorState):
        rendered = _render(factory("hello"))
        assert "hello" in rendered


def test_ui_state_is_immutable_renderable():
    state = UIState(kind="loading", message="wait")
    rendered = _render(state)
    assert "wait" in rendered


def test_canonical_module_exports_clear_all():
    import ui.states as states_module

    assert states_module.__all__
    assert len(states_module.__all__) == len(set(states_module.__all__))
    for name in states_module.__all__:
        assert hasattr(states_module, name)
