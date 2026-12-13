"""Regression guards for structured debug events.

Tool execution and model selection emit named, redacted diagnostic events.
This keeps the events present and secret-free as the code evolves.
"""

from __future__ import annotations

import logging

from utils.run_logging import RUN_LOGGER, log_event


def test_tool_and_model_debug_event_names_are_present() -> None:
    from pathlib import Path

    source = Path("src/agent/provider_selection.py").read_text(encoding="utf-8")
    runtime_source = Path("src/agent/runtime.py").read_text(encoding="utf-8")

    assert "providers.local_runtime_selected" in source
    assert "providers.online_model_selected" in source
    assert "providers.model_routed_for_tools" in source
    assert '"tool.started"' in runtime_source
    assert '"tool.completed"' in runtime_source
    assert '"tool.failed"' in runtime_source


def test_debug_events_drop_sensitive_fields(caplog) -> None:
    caplog.set_level(logging.INFO, logger=RUN_LOGGER.name)
    log_event(
        RUN_LOGGER,
        "test.sensitive_event",
        model="qwen3:8b",
        api_key="secret-value",
        prompt="full prompt text",
        arguments={"foo": "bar"},
    )

    record = caplog.records[-1]
    fields = getattr(record, "event_fields", {})
    assert "model" in fields
    assert "api_key" not in fields
    assert "prompt" not in fields
    assert "arguments" not in fields
