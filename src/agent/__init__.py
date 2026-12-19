"""Compatibility facade for the agent runtime and its public helpers.

The runtime was split into focused modules (``streaming``, ``task_commands``,
``memory_context`` and friends). This package keeps every helper importable from
``agent`` by falling back to the module that now owns the name.
"""

from . import prompts as _prompts
from . import runtime as _runtime

# Backwards-compatible aliases formerly imported by the runtime module.
_build_bounded_user_input = _prompts.build_bounded_user_input
trim_history_to_context_budget = _prompts.trim_history_to_context_budget

_LIGHT_HELPER_MODULES = (_prompts,)

_HEAVY_HELPER_NAMES = (
    "learning",
    "memory_context",
    "model_selection",
    "task_commands",
    "task_lease",
    "tool_display",
    "streaming",
)


def _load_heavy_module(name: str):
    import importlib

    return importlib.import_module(f".{name}", __name__)


def _try_load_heavy_module(name: str):
    try:
        return _load_heavy_module(name)
    except Exception:  # noqa: BLE001 - lazy module load boundary
        return None


__all__ = list(
    dict.fromkeys(
        [
            name
            for module in (_runtime, *_LIGHT_HELPER_MODULES)
            for name in vars(module)
            if not name.startswith("_")
        ]
        + ["_build_bounded_user_input", "trim_history_to_context_budget"]
    )
)


def __getattr__(name: str):
    for module in (_runtime, *_LIGHT_HELPER_MODULES):
        try:
            return getattr(module, name)
        except AttributeError:
            continue
    for mod_name in _HEAVY_HELPER_NAMES:
        helper = _try_load_heavy_module(mod_name)
        if helper is None:
            continue
        try:
            return getattr(helper, name)
        except AttributeError:
            continue
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
