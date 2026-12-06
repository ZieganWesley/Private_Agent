"""Lazy chat-model wrappers used until the configuration gate is confirmed.

The configuration summary has to display the chosen provider and model, but the
provider client must not be constructed until the user confirms the summary and
chooses to enter the chat.  These wrappers carry the constructor (and any tool
binding) as a callable and resolve it on first use.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any


class DeferredModel:
    """A chat model that is constructed by ``factory`` on first use."""

    __slots__ = ("_factory", "_resolved")

    def __init__(self, factory: Callable[[], Any]) -> None:
        self._factory = factory
        self._resolved: Any = None

    @property
    def resolved(self) -> bool:
        """Whether the underlying provider client has been constructed."""
        return self._resolved is not None

    def resolve(self) -> Any:
        """Construct the real model once and return it."""
        if self._resolved is None:
            self._resolved = self._factory()
        return self._resolved

    def bind_tools(self, tools: Any) -> DeferredModel:
        """Defer tool binding too, so binding cannot construct the model early."""
        return DeferredModel(lambda: self.resolve().bind_tools(tools))

    def __getattr__(self, name: str) -> Any:
        # Only called for attributes not defined on the wrapper itself.
        return getattr(self.resolve(), name)


def resolve_model(value: Any) -> Any:
    """Resolve one deferred model, leaving ordinary values untouched."""
    if isinstance(value, DeferredModel):
        return value.resolve()
    return value


def resolve_selection_models(selection: Any) -> Any:
    """Resolve ``selection.llm`` / ``llm_with_tools`` if they were deferred."""
    llm = getattr(selection, "llm", None)
    llm_with_tools = getattr(selection, "llm_with_tools", None)
    if not isinstance(llm, DeferredModel) and not isinstance(
        llm_with_tools, DeferredModel
    ):
        return selection
    resolved_llm = resolve_model(llm)
    resolved_llm_with_tools = resolve_model(llm_with_tools)
    try:
        from dataclasses import replace

        return replace(
            selection,
            llm=resolved_llm,
            llm_with_tools=resolved_llm_with_tools,
        )
    except TypeError, ValueError:
        # Test doubles or other selection-shaped objects may not be dataclasses.
        selection.llm = resolved_llm
        selection.llm_with_tools = resolved_llm_with_tools
        return selection


__all__ = [
    "DeferredModel",
    "resolve_model",
    "resolve_selection_models",
]
