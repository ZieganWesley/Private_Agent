"""Compatibility facade for the agent runtime and its public helpers.

The runtime was split into focused modules (``streaming``, ``task_commands``,
``memory_context`` and friends). This package keeps every helper importable from
``agent`` by falling back to the module that now owns the name.
"""

from . import runtime as _runtime

# Backwards-compatible aliases formerly imported by the runtime module.
def _build_bounded_user_input(*args, **kwargs):
    from . import prompts as _prompts
    return _prompts.build_bounded_user_input(*args, **kwargs)

def trim_history_to_context_budget(*args, **kwargs):
    from . import prompts as _prompts
    return _prompts.trim_history_to_context_budget(*args, **kwargs)

_LIGHT_HELPER_MODULES = ()

_HEAVY_HELPER_NAMES = ("learning", "memory_context", "model_selection", "task_commands", "task_lease", "tool_display", "prompts", "streaming")

def _load_heavy_module(name: str):
    import importlib
    return importlib.import_module(f".{name}", __name__)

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
        try:
            module = _load_heavy_module(mod_name)
        except Exception:
            continue
        try:
            return getattr(module, name)
        except AttributeError:
            continue
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
