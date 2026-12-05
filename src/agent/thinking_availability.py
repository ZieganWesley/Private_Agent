"""Helpers for deciding whether thinking slash commands are available.

Kept in a dedicated module so the runtime loop does not grow past the
monolith-size guard; re-exported from ``agent.runtime`` for compatibility.
"""

from __future__ import annotations

from typing import Any


def thinking_commands_disabled_for(capabilities: Any) -> bool:
    """Whether thinking slash commands are disabled for the active provider."""
    override = False
    try:
        from config import THINKING_OVERRIDE as _cfg_override

        override = override or bool(_cfg_override)
    except Exception:  # noqa: BLE001 - config lookup is best effort
        import logging

        from utils.run_logging import RUN_LOGGER, log_event

        log_event(
            RUN_LOGGER,
            "thinking_config_lookup_failed",
            level=logging.DEBUG,
            exc_info=True,
        )
    try:
        import agent.runtime as _runtime_mod

        override = override or bool(getattr(_runtime_mod, "THINKING_OVERRIDE", False))
    except Exception:  # noqa: BLE001 - runtime lookup is best effort
        import logging

        from utils.run_logging import RUN_LOGGER, log_event

        log_event(
            RUN_LOGGER,
            "thinking_runtime_lookup_failed",
            level=logging.DEBUG,
            exc_info=True,
        )
    return not (bool((capabilities or {}).get("thinking")) or override)


def is_thinking_command_blocked(user_input: str, capabilities: Any) -> bool:
    """Whether an invocation of a thinking slash command must be blocked."""
    tokens = (user_input or "").lower().split(None, 1)
    name = tokens[0] if tokens else ""
    if name not in {"/thinking", "/think", "/effort", "/think-status"}:
        return False
    return thinking_commands_disabled_for(capabilities)
