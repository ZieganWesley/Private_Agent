"""Context telemetry and inspection helpers (Phase 6).

Structured per-source usage reporting for one turn.  No source content is
included in the report; only names, token counts, budgets and overflow.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..prompts import token_count as _token_count


@dataclass
class ContextTelemetry:
    profile: str = "chat"
    total_tokens: int = 0
    budgets: dict[str, int] = field(default_factory=dict)
    requested: dict[str, int] = field(default_factory=dict)
    used: dict[str, int] = field(default_factory=dict)
    overflow: dict[str, int] = field(default_factory=dict)
    truncated: list[str] = field(default_factory=list)
    cacheable_prefix_tokens: int = 0
    invalidations: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "profile": self.profile,
            "total_tokens": int(self.total_tokens),
            "budgets": dict(self.budgets),
            "requested": dict(self.requested),
            "used": dict(self.used),
            "overflow": dict(self.overflow),
            "truncated": list(self.truncated),
            "cacheable_prefix_tokens": int(self.cacheable_prefix_tokens),
            "invalidations": int(self.invalidations),
            "sum_budgets": int(sum(self.budgets.values())),
            "sum_requested": int(sum(self.requested.values())),
            "sum_used": int(sum(self.used.values())),
            "usage_percent": (
                (sum(self.used.values()) / self.total_tokens * 100.0)
                if self.total_tokens > 0
                else 0.0
            ),
        }


def _source_text(source: Any) -> str:
    if source is None:
        return ""
    if hasattr(source, "text"):
        try:
            return str(source.text or "")
        except Exception:  # noqa: BLE001 - optional best-effort context feature
            return ""
    if isinstance(source, str):
        return source
    return str(source)


def build_context_telemetry(
    profile: str = "chat",
    total_tokens: int = 0,
    budgets: dict[str, int] | None = None,
    sources: Any = None,
    cacheable_prefix_tokens: int = 0,
    invalidations: int = 0,
    requested: dict[str, int] | None = None,
) -> ContextTelemetry:
    budgets = dict(budgets or {})
    requested = dict(requested or {})
    used: dict[str, int] = {}
    overflow: dict[str, int] = {}
    truncated: list[str] = []
    src_map = sources or {}
    # sources may be dict name->ContextSource or name->text
    for name, budget in budgets.items():
        src = src_map.get(name) if isinstance(src_map, dict) else None
        text = _source_text(src) if src is not None else ""
        # If not found in sources, maybe src_map maps name->text directly.
        if src is None and isinstance(src_map, dict) and name in src_map:
            val = src_map[name]
            if not hasattr(val, "text"):
                text = str(val or "")
        u = _token_count(text)
        used[name] = u
        requested.setdefault(name, u)
        # Overflow is measured against what the source asked to contribute,
        # not against the text after trimming, so trimming is visible.
        ov = max(0, int(requested.get(name, u)) - int(budget or 0))
        overflow[name] = ov
        if ov > 0:
            truncated.append(name)
    # ensure all sources present in used
    if isinstance(src_map, dict):
        for name in src_map:
            if name not in used:
                text = _source_text(src_map[name])
                if not hasattr(src_map[name], "text"):
                    text = str(src_map[name] or "")
                used[name] = _token_count(text)
                requested.setdefault(name, used[name])
                budgets.setdefault(name, 0)
                overflow[name] = max(
                    0, int(requested.get(name, used[name])) - budgets.get(name, 0)
                )
                if overflow[name] > 0:
                    truncated.append(name)
    return ContextTelemetry(
        profile=profile,
        total_tokens=int(total_tokens or 0),
        budgets=budgets,
        requested={name: int(value) for name, value in requested.items()},
        used=used,
        overflow=overflow,
        truncated=truncated,
        cacheable_prefix_tokens=int(cacheable_prefix_tokens or 0),
        invalidations=int(invalidations or 0),
    )


def log_context_allocation(report: Any, cache: Any = None) -> None:
    """Emit one redacted allocation event: names and counts only."""
    from utils.run_logging import RUN_LOGGER, log_event

    data = report if isinstance(report, dict) else {}
    log_event(
        RUN_LOGGER,
        "context.allocation",
        level=10,
        profile=data.get("profile"),
        total_tokens=data.get("total_tokens"),
        budgets=data.get("budgets"),
        requested=data.get("requested"),
        used=data.get("used"),
        overflow=data.get("truncated"),
        cache=cache,
    )


def configured_context_telemetry(window: int | None = None) -> dict[str, Any] | None:
    """Return the budget plan for one turn at the configured context window.

    ``--doctor`` runs outside a session, so it shows how the window *would* be
    divided instead of a turn's usage: budgets are real, ``used`` stays zero.
    The engine is forced on because this is a plan preview, not a feature flag.
    """
    try:
        from config import (
            APP_CONFIG,
            CONTEXT_OUTPUT_RESERVE_RATIO,
            CONTEXT_SAFETY_MARGIN_TOKENS,
            MAX_CONTEXT_TOKENS,
            MAX_OUTPUT_TOKENS,
        )

        from .context_engine import ContextEngine, start_turn_allocation

        total = int(window or MAX_CONTEXT_TOKENS)
        output_reserve = min(
            int(MAX_OUTPUT_TOKENS), max(1, int(total * CONTEXT_OUTPUT_RESERVE_RATIO))
        )
        engine = ContextEngine.from_config(APP_CONFIG)
        # Preview the plan even while the feature flag keeps the runtime on the
        # legacy path; the configured shares are the same either way.
        engine.enabled = True
        allocation = start_turn_allocation(
            engine,
            total,
            "",
            output_reserve=output_reserve,
            safety_margin=CONTEXT_SAFETY_MARGIN_TOKENS,
        )
        telemetry = dict(allocation.telemetry or {})
        return telemetry or None
    except Exception:  # noqa: BLE001 - optional inspection surface
        return None


def print_context_usage(telemetry: Any, print_fn, *, console: Any = None) -> None:
    """Print the last turn's usage report, swallowing optional-surface errors.

    On a colour-capable console each source gets a budget bar; everywhere else
    (``NO_COLOR``, no colour system, accessible mode, or no console at all) the
    plain ``used/budget`` text report is printed instead.
    """
    try:
        from ui.context_view import bars_supported, context_report_panel

        if bars_supported(console):
            print_fn(context_report_panel(telemetry))
        else:
            print_fn(format_context_report(telemetry))
    except Exception as exc:  # noqa: BLE001 - optional inspection surface
        print_fn(f"[warning][Context] {exc}[/warning]")


def format_context_report(telemetry: Any) -> str:
    data = telemetry.to_dict() if hasattr(telemetry, "to_dict") else (telemetry or {})
    lines = [f"Context usage ({data.get('profile', 'chat')}):"]
    budgets = data.get("budgets", {}) or {}
    used = data.get("used", {}) or {}
    requested = data.get("requested", {}) or {}
    for name in sorted(set(budgets) | set(used) | set(requested)):
        b = int(budgets.get(name, 0))
        u = int(used.get(name, 0))
        r = int(requested.get(name, u))
        lines.append(f"  {name}: requested={r} allocated={b} used={u}")
    lines.append(
        f"  total: used={data.get('sum_used', 0)} / {data.get('total_tokens', 0)} "
        f"(requested={data.get('sum_requested', 0)}; "
        f"{data.get('usage_percent', 0.0):.1f}%)"
    )
    if data.get("truncated"):
        lines.append(f"  overflow: {', '.join(data['truncated'])}")
    cache = data.get("cache") if isinstance(data.get("cache"), dict) else {}
    if cache:
        lines.append(
            "  cache prefix: "
            f"tokens={cache.get('prefix_tokens', 0)} "
            f"qualifies={bool(cache.get('qualifies'))} "
            f"invalidated={bool(cache.get('invalidated'))}"
        )
    return "\n".join(lines)


def build_runtime_context_report(
    effective_context: Any,
    prompt_history: Any,
    system_prompts: Any,
    enriched_input: Any,
    user_input: Any,
    allocation: Any = None,
) -> dict[str, Any] | None:
    """Build a structured per-turn context report (Phase 6).

    When the turn's ``ContextAllocation`` is supplied it is the single source
    of truth, including overflow measured before trimming.  Returns ``None``
    only when no report can be constructed.
    """
    if allocation is not None and getattr(allocation, "telemetry", None):
        return dict(allocation.telemetry)
    report = None
    try:
        from ..prompts import estimate_context_window

        report = {
            "profile": "chat",
            "total_tokens": int(effective_context),
            "budgets": {},
            "used": {
                "history": int(
                    estimate_context_window(
                        prompt_history,
                        "",
                        max_context=effective_context,
                        system_prompts=[],
                    ).get("tokens", 0)
                ),
            },
        }
    except Exception:  # noqa: BLE001 - best-effort reporting
        return None
    try:
        from .context_engine import ContextEngine
        from .context_engine import is_enabled as _is_enabled

        if _is_enabled():
            from config import APP_CONFIG

            eng = ContextEngine.from_config(APP_CONFIG)
            alloc = eng.allocate(
                effective_context,
                source_texts={
                    "system": "\n".join(
                        str(getattr(m, "content", "")) for m in (system_prompts or [])
                    ),
                    "history": "\n".join(
                        str(getattr(m, "content", "")) for m in (prompt_history or [])
                    ),
                    "user": enriched_input,
                },
                request_text=user_input,
            )
            report = alloc.telemetry or report
    except Exception:  # noqa: BLE001 - best-effort reporting
        import logging

        from utils.run_logging import RUN_LOGGER, log_event

        log_event(
            RUN_LOGGER,
            "context_telemetry_report_failed",
            level=logging.DEBUG,
            exc_info=True,
        )
    return report


__all__ = [
    "ContextTelemetry",
    "build_context_telemetry",
    "build_runtime_context_report",
    "configured_context_telemetry",
    "format_context_report",
    "log_context_allocation",
    "print_context_usage",
]
