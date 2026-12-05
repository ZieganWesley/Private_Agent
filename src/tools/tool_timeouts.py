"""Per-tool timeout table with a safe default.

Tools historically shared one global network timeout. This module gives each
tool its own configured timeout (seconds) and a safe default, so a single
slow tool cannot silently consume the whole turn budget and a fast tool is
not forced to wait for the slowest.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Mapping
from typing import Any

DEFAULT_TOOL_TIMEOUT = 30.0
MIN_TOOL_TIMEOUT = 0.1
MAX_TOOL_TIMEOUT = 600.0

# Per-tool overrides (seconds). Tools not listed use DEFAULT_TOOL_TIMEOUT.
TOOL_TIMEOUTS: dict[str, float] = {
    "run_shell_command": 120.0,
    "start_background_process": 30.0,
    "run_subagent": 300.0,
    "fetch_webpage": 30.0,
    "web_search": 30.0,
    "download_web_file": 120.0,
    "index_repository": 300.0,
    "transcribe_workspace_audio": 300.0,
    "capture_webcam_image": 30.0,
    "record_microphone_audio": 60.0,
}


def _coerce_timeout(value: Any, default: float) -> float:
    """Coerce *value* to a bounded timeout, falling back to *default*."""
    try:
        number = float(value)
    except TypeError, ValueError:
        return default
    if number <= 0:
        return default
    if number < MIN_TOOL_TIMEOUT:
        number = MIN_TOOL_TIMEOUT
    if number > MAX_TOOL_TIMEOUT:
        number = MAX_TOOL_TIMEOUT
    return number


def get_tool_timeout(
    tool_name: str | None = None,
    *,
    overrides: Mapping[str, Any] | None = None,
    default: float = DEFAULT_TOOL_TIMEOUT,
) -> float:
    """Return the timeout (seconds) for *tool_name*.

    Resolution order: explicit *overrides*, environment variable
    ``PRIVATE_AGENT_TOOL_TIMEOUT_<NAME>``, the built-in table, then *default*.
    A non-positive or unparseable value always falls back to the safe default.
    """
    name = str(tool_name or "").strip()
    base = default
    if name:
        base = TOOL_TIMEOUTS.get(name, default)
    if overrides and name and name in overrides:
        base = _coerce_timeout(overrides[name], base)
    if name:
        env_key = "PRIVATE_AGENT_TOOL_TIMEOUT_" + name.upper().replace("-", "_")
        env_value = os.environ.get(env_key)
        if env_value is not None:
            base = _coerce_timeout(env_value, base)
    return _coerce_timeout(base, default)


async def run_with_tool_timeout(
    tool_name: str | None,
    awaitable: Any,
    *,
    overrides: Mapping[str, Any] | None = None,
    default: float = DEFAULT_TOOL_TIMEOUT,
) -> Any:
    """Await *awaitable* bounded by the per-tool timeout."""
    timeout = get_tool_timeout(tool_name, overrides=overrides, default=default)
    return await asyncio.wait_for(awaitable, timeout=timeout)
