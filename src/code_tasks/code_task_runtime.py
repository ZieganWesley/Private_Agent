"""Restore the base tool environment after a code task finishes."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from typing import Any


def restore_code_task_environment(
    *,
    memory: Any,
    console: Any,
    previous_workspace_root: Any,
    base_tools_list: list[Any],
    capabilities: dict[str, Any],
    llm: Any,
    bind_tools: Callable[..., Any],
) -> tuple[list[Any], Any]:
    """Persist validation evidence and reset the workspace/tool bindings."""
    from sandbox import SandboxManager
    from tools import AVAILABLE_TOOLS, get_tool_context, set_tool_context

    SandboxManager.set_root(str(previous_workspace_root))
    context = get_tool_context()
    context.code_task = None
    set_tool_context(context)
    AVAILABLE_TOOLS.pop("run_project_unit_tests", None)
    AVAILABLE_TOOLS.pop("checkpoint_code_task", None)
    AVAILABLE_TOOLS.pop("finalize_code_task", None)
    tools_list = list(base_tools_list)
    llm_with_tools = llm
    if capabilities["tools"] is not False:
        try:
            llm_with_tools = bind_tools(llm, tools_list)
        except Exception:  # noqa: BLE001 - binding support varies by runtime
            console.print(
                "[warning]Could not restore the base tool set; "
                "tool calls are disabled for this model.[/warning]"
            )
    return tools_list, llm_with_tools


def record_code_task_validation(
    *,
    memory: Any,
    console: Any,
    result: Any,
) -> None:
    """Persist code-task evidence without breaking the cleanup path."""
    try:
        from agent.learning import _record_code_task_validation
        from tools import get_tool_context

        context = get_tool_context()
        _record_code_task_validation(
            memory,
            context.task_id,
            result,
            context.runtime_owner_id,
        )
    except (ValueError, sqlite3.Error, OSError) as exc:
        console.print(
            "[warning][Task validation warning] Code checks passed, "
            "but the evidence could not be persisted: "
            f"{type(exc).__name__}: {exc}[/warning]"
        )


__all__ = ["record_code_task_validation", "restore_code_task_environment"]
