"""Frozen presentation state shared by startup, confirmation and statistics.

The runtime still owns setup and provider discovery.  This module only derives
labels from those objects so the ready header, configuration summary and exit
panel cannot disagree about the selected provider, workspace or RAG state.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

_MARKUP = re.compile(r"\[/?[^\]]*\]")


def _plain(value: Any) -> str:
    return _MARKUP.sub("", str(value or "")).strip()


@dataclass(frozen=True)
class SessionPresentation:
    """A single, renderer-neutral view of the configured session."""

    provider: str
    model: str
    permission: str
    workspace: str
    workspace_enabled: bool
    rag_path: str
    rag_enabled: bool
    rag_active: bool
    rag_detail: str
    session_id: str
    mode: str
    thinking_enabled: bool
    thinking_effort: str
    skills_count: int
    capabilities: Mapping[str, Any]
    resumed_messages: int = 0

    @classmethod
    def from_setup(cls, setup: Any, selection: Any = None) -> SessionPresentation:
        """Derive presentation facts without inventing demo values."""
        runtime = getattr(selection, "selected_local_runtime", None)
        provider_type = str(
            getattr(selection, "provider_type", "")
            or getattr(setup, "provider_type", "")
        )
        if provider_type == "local" and runtime is not None:
            provider = f"Local ({runtime.name})"
        elif provider_type:
            provider = "Online"
        else:
            provider = "Unknown provider"
        rag_path = str(
            getattr(setup, "rag_label", "") or getattr(setup, "docs_input", "") or ""
        )
        rag_enabled = getattr(setup, "rag_enabled", None)
        if rag_enabled is None:
            rag_enabled = bool(rag_path)
        workspace = str(
            getattr(setup, "workspace_label", "")
            or getattr(setup, "workspace", "")
            or ""
        )
        workspace_enabled = bool(getattr(setup, "workspace_enabled", True))
        return cls(
            provider=provider,
            model=str(
                getattr(selection, "selected_model", "") or getattr(setup, "model", "")
            ),
            permission=str(getattr(setup, "permission_mode", "")).title(),
            workspace=workspace,
            workspace_enabled=workspace_enabled,
            rag_path=rag_path,
            rag_enabled=bool(rag_enabled),
            rag_active=bool(getattr(setup, "is_rag_active", False)),
            rag_detail=str(getattr(setup, "rag_detail", "") or ""),
            session_id=str(getattr(setup, "session_id", "") or ""),
            mode=_plain(getattr(setup, "mode_label", "")) or "Agent",
            thinking_enabled=bool(getattr(setup, "thinking_enabled", False)),
            thinking_effort=str(getattr(setup, "thinking_effort", "med")),
            skills_count=len(getattr(setup, "loaded_skills", {}) or {}),
            capabilities=dict(getattr(selection, "capabilities", {}) or {}),
            resumed_messages=len(getattr(selection, "chat_history", []) or []),
        )

    @classmethod
    def for_runtime(
        cls,
        setup: Any,
        selection: Any,
        *,
        workspace_fallback: str = "",
        rag_active: bool | None = None,
    ) -> SessionPresentation:
        """Build presentation state for the live runtime, filling safe gaps."""
        from dataclasses import replace

        presentation = cls.from_setup(setup, selection)
        if not presentation.workspace and workspace_fallback:
            presentation = replace(presentation, workspace=str(workspace_fallback))
        if rag_active is True and not presentation.rag_active:
            presentation = replace(presentation, rag_active=True, rag_detail="")
        return presentation

    def rag_status(self) -> str:
        """Return the reference UI's disabled/active/inactive label."""
        if not self.rag_enabled:
            return "disabled"
        if self.rag_active:
            return "active"
        detail = f" ({self.rag_detail})" if self.rag_detail else ""
        return f"inactive{detail}"

    def ready_header(self, *, width: int | None = None, isolation: str = ""):
        """Build the ready header from this presentation's real values."""
        from .startup import ready_header

        return ready_header(
            model=self.model,
            provider=self.provider,
            permission=self.permission,
            isolation=isolation or "Available",
            workspace=self.workspace,
            rag=self.rag_path if self.rag_enabled else "disabled",
            rag_active=self.rag_active,
            rag_detail=self.rag_detail,
            rag_enabled=self.rag_enabled,
            skills=self.skills_count,
            capabilities=dict(self.capabilities),
            width=width,
        )


__all__ = ["SessionPresentation"]
