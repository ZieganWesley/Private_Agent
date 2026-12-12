"""Best-effort recording of agent runtime metrics.

The agent writes metrics to the shared ``AgentMetrics`` SQLite table. A metrics
failure must never break a turn, so every error here is ignored.
"""

from __future__ import annotations

import contextlib
from typing import Any

_sink: Any | None = None


def _get_sink() -> Any | None:
    """Return the shared sink, or None when metrics are unavailable."""
    global _sink
    if _sink is not None:
        return _sink
    with contextlib.suppress(Exception):
        from repository_intelligence.metrics import AgentMetrics

        _sink = AgentMetrics()
    return _sink


def record(
    kind: str,
    name: str,
    value: float = 1.0,
    labels: dict[str, Any] | None = None,
) -> None:
    """Record one metric event; do nothing when the sink is unavailable."""
    sink = _get_sink()
    if sink is None:
        return
    with contextlib.suppress(Exception):
        sink.record(kind, name, value, labels or {})


def close() -> None:
    """Close the shared sink and release the connection."""
    global _sink
    sink, _sink = _sink, None
    if sink is not None:
        with contextlib.suppress(Exception):
            sink.close()


def set_sink(sink: Any | None) -> None:
    """Replace the shared sink. Test seam."""
    global _sink
    _sink = sink
