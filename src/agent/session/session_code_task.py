"""Isolated code-task workspace setup for one turn of a session.

Extracted from ``src/agent/session/session_run_turns.py``. The sequence is
unchanged: check the approved scope, journal the action, create the
workspace, register the code-task tools and print the git policy.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class CodeWorkspacePrep:
    """The workspace and the rebound model state for one code-task turn."""

    workspace: Any
    permission_mode: str
    tools_list: list[Any]
    llm_with_tools: Any


async def prepare_code_workspace(
    *,
    user_input: str,
    permission_mode: str,
    memory: Any,
    session_ui: Any,
    isolation_warning: str | None,
    provider_type: str,
    online_selection: Mapping[str, Any],
    capabilities: Mapping[str, Any],
    base_tools_list: list[Any],
    llm: Any,
    llm_with_tools: Any,
    tools_list: list[Any],
    cleanup_code_task: Callable[..., str | None],
) -> CodeWorkspacePrep | None:
    """Create the approved code workspace. ``None`` means skip this turn."""
    from .. import runtime as _rt

    turn_permission_mode = permission_mode
    active_code_workspace = None
    approved_coding_scope = _rt._approved_coding_task_scope(memory)
    if approved_coding_scope is None:
        session_ui.print(
            "[warning][Plan approval required][/warning] Run /plan, "
            "save the coding checklist from the approved request, "
            "review and approve it with /tasks (including the "
            "source project scope), then run /code for the next "
            "request. The active approved plan selected in "
            "ToolContext is used; you do not need to repeat the "
            "original wording. "
            "No code workspace was created."
        )
        return None
    access_level = approved_coding_scope["access_level"]
    turn_permission_mode = _rt._coding_permission_mode(access_level)
    if isolation_warning:
        session_ui.print(
            "[error][Code task unavailable][/error] Isolated project "
            f"execution is disabled on this host: {isolation_warning}"
        )
        return None
    if provider_type == "online" and not online_selection["allow_tools"]:
        session_ui.print(
            "[error]This online session has local tool access disabled. "
            "Select Local or explicitly enable tools in a new Online session "
            "to run a code task.[/error]"
        )
        return None
    if capabilities["tools"] is False:
        session_ui.print(
            "[error]The selected model cannot call tools, so it cannot "
            "safely execute this code task.[/error]"
        )
        return None
    source_path = None
    if approved_coding_scope is not None:
        source_path = approved_coding_scope.get("source_path")
    workspace_action_id = None
    try:
        workspace_action_id = await _rt.asyncio.to_thread(
            memory.begin_task_action,
            _rt.get_tool_context().task_id,
            _rt.get_tool_context().runtime_owner_id,
            f"runtime-workspace-{_rt.uuid.uuid4().hex}",
            (
                "create_isolated_code_workspace"
                if _rt._coding_uses_isolated_copy(access_level)
                else "attach_direct_code_workspace"
            ),
            {
                "goal": user_input,
                "output_root": _rt.CODE_OUTPUT_ROOT,
                "source_path": source_path,
                "access_level": access_level,
                "network_access": _rt._coding_allows_command_network(access_level),
            },
            lease_seconds=int(_rt.TASK_LEASE_SECONDS),
        )
    except (ValueError, _rt.sqlite3.Error, OSError) as exc:
        session_ui.print(
            "[error][Task journal error] No code workspace was "
            f"created because action intent could not be saved: {exc}[/error]"
        )
        return None
    try:
        active_code_workspace = _rt.CodeTaskWorkspace.create(
            user_input,
            _rt.CODE_OUTPUT_ROOT,
            source_path=source_path,
            direct_source=not _rt._coding_uses_isolated_copy(access_level),
            allow_network=_rt._coding_allows_command_network(access_level),
        )
    except Exception as exc:  # noqa: BLE001 - workspace creation mixes git/OS/library failures; resolve the action
        try:
            await _rt.asyncio.to_thread(
                memory.finish_task_action,
                workspace_action_id,
                "outcome_unknown",
            )
        except (ValueError, _rt.sqlite3.Error, OSError) as journal_exc:
            session_ui.print(
                "[error][Task journal error] Could not persist "
                f"workspace failure outcome: {journal_exc}[/error]"
            )
        session_ui.print(
            "[error][Code workspace error] Creation failed; inspect "
            f"the isolated output location before retrying: {exc}[/error]"
        )
        active_code_workspace = None
        _tool_context = _rt.get_tool_context()
        _tool_context.code_task = None
        _rt.set_tool_context(_tool_context)
        with _rt.contextlib.suppress(ValueError, _rt.sqlite3.Error, OSError):
            await _rt.asyncio.to_thread(
                memory.set_task_status,
                _tool_context.task_id,
                "cancelled",
                owner_id=getattr(_tool_context, "runtime_owner_id", None),
            )
    else:
        workspace_digest = _rt.hashlib.sha256(
            (
                str(active_code_workspace.root)
                if active_code_workspace is not None
                else "no workspace returned"
            ).encode("utf-8")
        ).hexdigest()
        try:
            await _rt.asyncio.to_thread(
                memory.finish_task_action,
                workspace_action_id,
                "outcome_observed",
                workspace_digest,
            )
        except (ValueError, _rt.sqlite3.Error, OSError) as exc:
            session_ui.print(
                "[error][Task journal error] Workspace creation "
                "returned, but its outcome could not be saved; "
                f"inspect it before retrying: {exc}[/error]"
            )
            active_code_workspace = None
    if active_code_workspace is None:
        session_ui.print(
            "[warning]Code task cancelled. Code tools were not started. Inspect task "
            "actions and the isolated output path before retrying.[/warning]"
        )
        return None
    _rt.SandboxManager.set_root(str(active_code_workspace.root))
    _tool_context = _rt.get_tool_context()
    _tool_context.code_task = active_code_workspace
    _rt.set_tool_context(_tool_context)
    _rt.AVAILABLE_TOOLS["run_project_unit_tests"] = _rt.run_project_unit_tests
    _rt.AVAILABLE_TOOLS["checkpoint_code_task"] = _rt.checkpoint_code_task
    _rt.AVAILABLE_TOOLS["finalize_code_task"] = _rt.finalize_code_task
    tools_by_name = {tool.name: tool for tool in base_tools_list}
    tools_by_name.update(
        {
            tool.name: tool
            for tool in (
                _rt.run_project_unit_tests,
                _rt.checkpoint_code_task,
                _rt.finalize_code_task,
            )
        }
    )
    tools_list = list(tools_by_name.values())
    try:
        llm_with_tools = _rt._bind_tools(llm, tools_list)
    except Exception as exc:  # noqa: BLE001 - bind_tools errors depend on the model; abort the code task
        session_ui.print(
            f"[error]Could not bind the code-task tools ({type(exc).__name__}); "
            "no code was written.[/error]"
        )
        cleanup_code_task(finalize=False)
        return None
    git_policy = (
        "A local Git repository is initialized inside this isolated project. "
        "Use checkpoint_code_task after each completed microtask/subtask; "
        "it runs unit tests before committing only the specified changed paths. "
        "Finish with tests and a verified local checkpoint."
        if active_code_workspace.git_enabled
        else "This is a user-selected direct workspace. Do not create "
        "Git commits; run project tests and report concrete validation "
        "evidence."
        if active_code_workspace.direct_source
        else "The user explicitly approved continuing without Git. Do not claim "
        "commits/checkpoints exist. Create or update a unit-test file, run "
        "run_project_unit_tests, and report the missing Git history."
    )
    session_ui.print(
        f"[bold info][Code Task][/bold info] Workspace: "
        f"{active_code_workspace.root} | "
        f"Access level: {access_level}\n{git_policy}"
    )

    return CodeWorkspacePrep(
        workspace=active_code_workspace,
        permission_mode=turn_permission_mode,
        tools_list=tools_list,
        llm_with_tools=llm_with_tools,
    )
