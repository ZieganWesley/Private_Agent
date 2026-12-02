"""Provider selection helpers for the interactive runtime.

Re-exports the provider/model selection entry point from ``agent.runtime`` so
callers can depend on this focused module without pulling in the whole
runtime. The implementation still lives in ``agent.runtime`` for now; migration
of the body is incremental.
"""
from __future__ import annotations

from .runtime import _choose_provider

__all__ = ["_choose_provider"]
