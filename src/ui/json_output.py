"""JSON event output for non-interactive mode (Part F7)."""

from __future__ import annotations

import json
import sys
from typing import Any

# Bumped only when an emitted key changes meaning or is removed. New keys are
# additive and keep the version, so an older reader keeps working.
JSON_SCHEMA_VERSION = 1


def event_line(event: Any) -> str:
    """Return one versioned JSON line, trailing newline included.

    Every headless line of the stream — event, response or bus payload — goes
    through this helper, so a consumer can always read ``schema_version``
    first and refuse a stream it does not understand.
    """
    payload = event if isinstance(event, dict) else _to_dict(event)
    # The writer owns the version: a payload key cannot relabel the stream.
    record = {**payload, "schema_version": JSON_SCHEMA_VERSION}
    return json.dumps(record, default=str) + "\n"


def emit_event(event: Any) -> None:
    """Emit an event as one versioned JSON line to stdout."""
    sys.stdout.write(event_line(event))
    sys.stdout.flush()


def _to_dict(event: Any) -> dict[str, Any]:
    if hasattr(event, "__dataclass_fields__"):
        from dataclasses import asdict

        return asdict(event)
    if hasattr(event, "__dict__"):
        return dict(event.__dict__)
    return {"value": str(event)}
