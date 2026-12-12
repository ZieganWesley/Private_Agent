"""Tool-round and tool-call limits for one agent turn.

Local runtimes use the configured caps. An online session uses the caps only
when the user consented to them during model selection.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class TurnLimits:
    """Resolved limits for one turn; None means uncapped."""

    rounds: int | None
    calls: int | None

    @property
    def enforced(self) -> bool:
        return self.rounds is not None and self.calls is not None

    def instruction(self) -> str:
        """Return the sentence that tells the model its budget."""
        if not self.enforced:
            return "Tool rounds and total tool-call count are uncapped. "
        return f"At most {self.rounds} tool rounds and {self.calls} tool calls. "

    def stop_message(self) -> str:
        """Return the reason a pending tool call was not run."""
        if self.enforced:
            return (
                "Error: The configured tool-call limit was reached. "
                "The requested task is not verified complete."
            )
        return (
            "Error: The request time budget was reached. "
            "The requested task is not verified complete."
        )


def resolve_turn_limits(
    *,
    provider_type: str,
    online_selection: dict[str, Any] | None,
    max_rounds: int,
    max_calls: int,
    skill_max_iterations: int | None = None,
) -> TurnLimits:
    """Resolve the round and call limits for one turn."""
    enforced = True
    if provider_type == "online":
        enforced = bool(
            online_selection and online_selection.get("enforce_tool_call_limits", False)
        )
    if not enforced:
        return TurnLimits(rounds=None, calls=None)
    rounds = max_rounds
    if skill_max_iterations:
        rounds = min(rounds, skill_max_iterations)
    return TurnLimits(rounds=rounds, calls=max_calls)
