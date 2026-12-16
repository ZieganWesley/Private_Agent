"""Slash-command handling for one turn of an interactive session.

Extracted from ``src/agent/session/session_run_turns.py``. The chain is
unchanged: each branch prints its result, updates its slice of the session
state and returns one action for the turn loop.
"""

from __future__ import annotations

import functools
from dataclasses import dataclass, field
from typing import Any

from ui import json_output

from .session_turn_loop import compaction_notice


@dataclass
class TurnCommandState:
    """The per-turn state that the command chain reads and updates."""

    user_input: str = ""
    chat_history: list[Any] = field(default_factory=list)
    context_summary: str = ""
    startup_memory_context: str = ""
    session_summary_saved: bool = False
    last_user_request: str = ""
    pending_folder_context: str = ""
    pending_folder_context_files: tuple[str, ...] = ()
    pending_folder_context_bytes: int = 0
    planning_mode_persistent: bool = False
    coding_mode_armed: bool = False
    selected_skill_key: str | None = None
    loaded_skills: dict[str, Any] = field(default_factory=dict)
    thinking_enabled: bool = False
    thinking_effort: str = "medium"
    llm: Any = None
    llm_with_tools: Any = None
    tools_list: list[Any] = field(default_factory=list)
    vectorstore: Any = None
    pending_user_input: Any = None
    model_selection_failed: bool = False


async def handle_turn_commands(
    state: TurnCommandState,
    *,
    memory: Any,
    session_id: str,
    session_ui: Any,
    chat_screen: Any,
    non_interactive: bool,
    output: str,
    permission_mode: str,
    provider_type: str,
    selected_local_runtime: Any,
    selected_model: str,
    capabilities: dict[str, Any],
    include_private_context: bool,
    network_consent_state: Any,
    docs_input: str,
    skills_folder_input: str,
    custom_slash_commands: dict[str, Any],
    maintenance_prompt: Any,
    cli_input_history: Any,
    isolation_warning: str | None,
) -> str:
    """Handle one prompt command; return the action for the turn loop."""
    from .. import agent_metrics as _metrics
    from .. import runtime as _rt

    user_input = state.user_input
    chat_history = state.chat_history
    context_summary = state.context_summary
    startup_memory_context = state.startup_memory_context
    session_summary_saved = state.session_summary_saved
    last_user_request = state.last_user_request
    pending_folder_context = state.pending_folder_context
    pending_folder_context_files = state.pending_folder_context_files
    pending_folder_context_bytes = state.pending_folder_context_bytes
    planning_mode_persistent = state.planning_mode_persistent
    coding_mode_armed = state.coding_mode_armed
    selected_skill_key = state.selected_skill_key
    loaded_skills = state.loaded_skills
    thinking_enabled = state.thinking_enabled
    thinking_effort = state.thinking_effort
    llm = state.llm
    llm_with_tools = state.llm_with_tools
    tools_list = state.tools_list
    vectorstore = state.vectorstore
    model_selection_failed = state.model_selection_failed
    _pending_user_input = state.pending_user_input

    def clear_context_after_data_reset(scopes: frozenset[str]) -> None:
        nonlocal chat_history, context_summary, startup_memory_context
        nonlocal session_summary_saved
        if "sqlite" in scopes:
            chat_history = []
            context_summary = ""
            startup_memory_context = ""
            session_summary_saved = False

    def _finish(action: str) -> str:
        """Copy the working values back to the state and return the action."""
        state.user_input = user_input
        state.chat_history = chat_history
        state.context_summary = context_summary
        state.startup_memory_context = startup_memory_context
        state.session_summary_saved = session_summary_saved
        state.last_user_request = last_user_request
        state.pending_folder_context = pending_folder_context
        state.pending_folder_context_files = pending_folder_context_files
        state.pending_folder_context_bytes = pending_folder_context_bytes
        state.planning_mode_persistent = planning_mode_persistent
        state.coding_mode_armed = coding_mode_armed
        state.selected_skill_key = selected_skill_key
        state.loaded_skills = loaded_skills
        state.thinking_enabled = thinking_enabled
        state.thinking_effort = thinking_effort
        state.llm = llm
        state.llm_with_tools = llm_with_tools
        state.tools_list = tools_list
        state.vectorstore = vectorstore
        state.pending_user_input = _pending_user_input
        state.model_selection_failed = model_selection_failed
        return action

    _custom_command_name = ""
    if user_input.startswith("/"):
        _custom_command_name = user_input.split(None, 1)[0].lower()
    if _custom_command_name in custom_slash_commands:
        _custom_command_args = user_input[len(_custom_command_name) :].strip()
        _custom_command_content = custom_slash_commands[_custom_command_name]
        if _custom_command_args:
            _custom_command_content = (
                _custom_command_content + "\n\nArguments: " + _custom_command_args
            )
        user_input = _custom_command_content
        _rt.console.print(f"[info][Command][/info] Running {_custom_command_name}")
    if user_input and not user_input.startswith("/"):
        last_user_request = user_input
    (
        _handled,
        _cont,
        user_input,
        chat_history,
        context_summary,
        last_user_request,
    ) = _rt.command_dispatch.handle_session_command(
        user_input,
        chat_history,
        context_summary,
        last_user_request,
        _rt.SandboxManager.get_root(),
        _rt.console,
    )
    if _handled and _cont:
        if (
            user_input.lower() == "/new"
            and chat_screen is not None
            and hasattr(chat_screen, "reset_with_banner")
        ):
            chat_screen.reset_with_banner()
        return _finish("continue")
    from ..interactive import resolve_footer_command

    _footer_action = resolve_footer_command(user_input)
    if _footer_action == "scroll" and _rt.handle_scroll_command(
        user_input, chat_screen=chat_screen, session_ui=session_ui
    ):
        return _finish("continue")
    if _footer_action == "help":
        from ..commands.help import print_help

        print_help(
            session_ui,
            grouped=_rt.GROUPED_HELP,
            non_interactive=non_interactive,
            console=_rt.console,
        )
        return _finish("continue")
    _mission_input = _rt._mission_slash_command(
        user_input, memory, session_id, session_ui
    )
    if _mission_input is None:
        return _finish("continue")
    user_input = _mission_input
    if user_input.lower() == "/doctor":
        _rt._run_doctor_command(session_ui=session_ui, non_interactive=non_interactive)
        return _finish("continue")
    if user_input.lower() == "/context":
        if not pending_folder_context:
            session_ui.print("[info][Context][/info] No folder context is queued.")
        else:
            table = _rt.Table(
                title="Queued request context (next prompt only)",
                box=None,
                show_header=False,
            )
            table.add_column("Field", style="cyan")
            table.add_column("Value", overflow="fold")
            table.add_row("Files", str(len(pending_folder_context_files)))
            table.add_row(
                "Total size",
                f"{pending_folder_context_bytes:,} bytes",
            )
            for file_path in pending_folder_context_files:
                table.add_row("Included", file_path)
            session_ui.print(table)
            if provider_type == "online":
                session_ui.print(
                    "[warning]This context will be sent to the selected "
                    "online provider with your next prompt.[/warning]"
                )
        return _finish("continue")
    if user_input.lower() in {
        "/context report",
        "/context stats",
        "/context usage",
    }:
        from ..context.context_telemetry import print_context_usage

        print_context_usage(
            _rt._CONTEXT_REPORT_STATE.get("value", {}) or {},
            session_ui.print,
            console=session_ui.console,
        )
        return _finish("continue")
    from ..providers.provider_report import handle_provider_command

    if handle_provider_command(user_input, session_ui.print):
        return _finish("continue")
    if user_input.lower() == "/context clear":
        pending_folder_context = ""
        pending_folder_context_files = ()
        pending_folder_context_bytes = 0
        session_ui.print("[success][Context][/success] Queued context cleared.")
        return _finish("continue")
    if user_input.lower().startswith("/context "):
        session_ui.print(
            "[warning][Context][/warning] Use `/context` to review "
            "queued files or `/context clear` to remove them."
        )
        return _finish("continue")
    if _footer_action == "status":
        from ..commands.status import print_session_status

        print_session_status(
            session_ui,
            provider_type,
            (selected_local_runtime.name if selected_local_runtime is not None else ""),
            selected_model,
            permission_mode,
            str(_rt.SandboxManager.get_root()),
            (f"active — {docs_input}" if vectorstore and docs_input else "inactive"),
            bool(pending_folder_context),
            len(pending_folder_context_files),
            pending_folder_context_bytes,
            _rt._CONTEXT_REPORT_STATE.get("value") or {},
            network_consent_state,
        )
        return _finish("continue")
    if user_input.lower() == "/undo":
        undo_outcome = await _rt.asyncio.to_thread(
            _rt.undo_last_turn,
            memory,
            session_id,
            workspace_root=_rt.SandboxManager.get_root(),
        )
        if undo_outcome.history_changed:
            chat_history = await _rt.asyncio.to_thread(
                memory.get_history,
                session_id,
                _rt.MAX_HISTORY_MESSAGES,
            )
            context_summary = ""
            session_summary_saved = await _rt.asyncio.to_thread(
                memory.ends_with_summary, session_id
            )
            if chat_screen is not None and hasattr(chat_screen, "reset_with_banner"):
                chat_screen.reset_with_banner()
        session_ui.print(undo_outcome.message)
        return _finish("continue")
    lowered_input = user_input.strip().lower()
    if (
        lowered_input == "/expand"
        or lowered_input == "/last"
        or lowered_input.startswith("/last ")
    ):
        from .. import tool_display as _tool_display

        _tool_display.display_expanded_tool_result(user_input, session_ui=session_ui)
        return _finish("continue")
    if user_input.lower() == "/add" or user_input.lower().startswith("/add "):
        folder_argument = user_input[len("/add") :].strip()
        if not folder_argument:
            session_ui.print(
                "[warning][Context][/warning] Usage: "
                "`/add <workspace-relative-folder>`."
            )
            return _finish("continue")
        try:
            (
                pending_folder_context,
                pending_folder_context_files,
                folder_context_bytes,
            ) = await _rt.asyncio.to_thread(_rt.include_folder_context, folder_argument)
            pending_folder_context_bytes = folder_context_bytes
        except (OSError, ValueError) as exc:
            session_ui.print(f"[error][Folder context error] {exc}[/error]")
            return _finish("continue")
        session_ui.print(
            "[success][Context][/success] Added "
            f"{len(pending_folder_context_files)} file(s) "
            f"({folder_context_bytes} bytes) from that folder to the "
            "next request only. A new `/add` replaces previously "
            "queued folder context."
        )
        return _finish("continue")
    if user_input.lower() == "/maintenance" or user_input.lower().startswith(
        "/maintenance "
    ):
        from ..commands import maintenance as _maintenance_command

        _maint_arg = user_input[len("/maintenance") :].strip() or None
        try:
            vectorstore = await _maintenance_command.handle_maintenance_command(
                memory=memory,
                llm=llm,
                allow_model_episode_context=include_private_context,
                local_model_suggestions_allowed=provider_type == "local",
                rag_docs_path=docs_input or None,
                vectorstore=vectorstore,
                on_data_reset=clear_context_after_data_reset,
                input_fn=functools.partial(
                    maintenance_prompt,
                    session_ui=session_ui,
                    chat_screen=chat_screen,
                    input_history=cli_input_history,
                ),
                initial_command=_maint_arg,
            )
        except KeyboardInterrupt, EOFError, _rt.asyncio.CancelledError:
            _rt._acknowledge_interrupt()
            session_ui.print("[info]Maintenance[/info] cancelled; back to the chat.")
        return _finish("continue")
    if user_input.lower() in {"/plan", "/plan on"}:
        from ..commands import plan as _plan_command

        planning_mode_persistent = _plan_command.handle_plan_command(
            user_input, planning_mode_persistent, session_ui
        )
        return _finish("continue")
    if user_input.lower() == "/plan off":
        from ..commands import plan as _plan_command

        planning_mode_persistent = _plan_command.handle_plan_command(
            user_input, planning_mode_persistent, session_ui
        )
        return _finish("continue")
    if user_input.lower() == "/code":
        from ..commands import plan as _plan_command

        coding_mode_armed = _plan_command.handle_code_command(session_ui)
        return _finish("continue")
    if user_input.lower() == "/skills" or user_input.lower().startswith("/skills "):
        from ..commands import skills as _skills_command

        selected_skill_key, loaded_skills = _skills_command.handle_skills_command(
            user_input, loaded_skills, selected_skill_key, session_ui
        )
        return _finish("continue")
    if user_input.lower() == "/tasks":
        from ..commands import tasks as _tasks_command

        result = await _tasks_command.handle_tasks_command(
            memory=memory,
            session_id=session_id,
            skills_folder_input=skills_folder_input,
            loaded_skills=loaded_skills,
            session_ui=session_ui,
            console=_rt.console,
        )
        approved_task_id, loaded_skills, new_user_input = result
        if new_user_input:
            _pending_user_input = new_user_input
            return _finish("continue")
        if approved_task_id is None:
            return _finish("continue")
        approved_task = await _rt._load_task(memory, approved_task_id)
        if not (
            approved_task
            and approved_task["status"] == "active"
            and approved_task["approved_revision"] == approved_task["revision"]
            and approved_task["approved_digest"] == approved_task["digest"]
        ):
            session_ui.print(
                "[warning][Task not started][/warning] The task is no "
                "longer active with current approval; no execution "
                "was started. Review it with `/tasks`."
            )
            return _finish("continue")
        _pending_user_input = approved_task["goal"]
        session_ui.print(
            "[success][Task started][/success] Continuing with the "
            "approved plan automatically; no need to repeat the "
            "request. Enter `pause` via `/tasks` to stop it."
        )
        return _finish("continue")
    if user_input.lower() == "/list_tools":
        catalog = _rt.describe_tool_catalog()
        unavailable_names = {
            entry["name"]
            for entry in catalog
            if _rt._tool_unavailable_reason(
                entry["name"],
                provider_type=provider_type,
                capabilities=capabilities,
                isolation_warning=isolation_warning,
            )
        }
        _rt._print_tool_catalog(
            catalog,
            unavailable_names=unavailable_names,
        )
        return _finish("continue")
    if _rt._is_thinking_command_blocked(user_input, capabilities):
        session_ui.print(
            f"[warning]'{user_input.lower()}' is disabled: the active provider's API does not support changing thinking status or effort.[/warning]"
        )
        return _finish("continue")
    if _footer_action == "thinking" and user_input in {
        "/thinking on",
        "/thinking off",
    }:
        from ..commands import think as _think_command

        thinking_enabled, new_llm, new_llm_with_tools = (
            _think_command.handle_think_toggle(
                command=user_input,
                selected_model=selected_model,
                selected_local_runtime=selected_local_runtime,
                thinking_effort=thinking_effort,
                capabilities=capabilities,
                tools_list=tools_list,
                session_ui=session_ui,
                make_model=_rt._make_selected_local_chat_model,
                bind_tools=_rt._bind_tools,
            )
        )
        if new_llm is not None:
            llm = new_llm
            llm_with_tools = new_llm_with_tools
        session_ui.bind(
            thinking_enabled=thinking_enabled,
            thinking_effort=thinking_effort,
        )
        return _finish("continue")

    if _footer_action == "effort":
        parts = user_input.lower().split()
        if len(parts) != 2 or parts[1] not in {"low", "medium", "high"}:
            session_ui.print("[warning]Usage: /effort low|medium|high[/warning]")
            return _finish("continue")
        thinking_effort = parts[1]
        session_ui.bind(
            thinking_enabled=thinking_enabled,
            thinking_effort=thinking_effort,
        )
        if capabilities["thinking"] is not True:
            session_ui.print(
                f"[warning]Model '{selected_model}' does not declare thinking support; "
                "the effort setting is saved but inactive.[/warning]"
            )
        else:
            llm = _rt._make_selected_local_chat_model(
                selected_local_runtime,
                selected_model,
                thinking_enabled=thinking_enabled,
                thinking_effort=thinking_effort,
                capabilities=capabilities,
            )
            llm_with_tools = (
                _rt._bind_tools(llm, tools_list)
                if capabilities["tools"] is not False
                else llm
            )
        return _finish("continue")
    if user_input.lower() == "/think-status":
        from ..commands import think as _think_command

        _think_command.handle_think_status(
            selected_model=selected_model,
            thinking_enabled=thinking_enabled,
            thinking_effort=thinking_effort,
            capabilities=capabilities,
            session_ui=session_ui,
        )
        return _finish("continue")
    if user_input.lower() == "/hardware-status":
        from ..commands import think as _think_command

        _think_command.handle_hardware_status(
            provider_type=provider_type,
            selected_local_runtime=selected_local_runtime,
            session_ui=session_ui,
        )
        return _finish("continue")
    if user_input.lower() == "/summarize":
        if session_summary_saved:
            session_ui.print(
                "[info][Memory][/info] Nothing new since the last summary."
            )
        else:
            session_summary_saved = await _rt._summarize_and_save_session(
                _rt.console,
                memory,
                llm,
                session_id,
                _rt._history_with_summary(context_summary, chat_history),
                provider_type,
                reason="on demand",
                model_name=selected_model,
            )
        return _finish("continue")
    if user_input.lower() == "/compact":
        if not chat_history:
            session_ui.print("[info][Context][/info] Nothing to compact yet.")
            return _finish("continue")
        chat_history, context_summary = await _rt.compact_history(
            llm,
            chat_history,
            context_summary,
            keep_recent=0,
            max_chars=_rt.CONTEXT_SUMMARY_CHARS,
            source_token_limit=max(200, _rt.MAX_CONTEXT_TOKENS // 4),
            notify=functools.partial(compaction_notice, session_ui=session_ui),
            model_name=selected_model,
        )
        session_ui.print(
            "[success][Context][/success] Compacted into a working summary "
            f"({len(context_summary)} chars); {len(chat_history)} message(s) kept verbatim."
        )
        return _finish("continue")
    if _footer_action == "exit":
        if non_interactive:
            if output == "json":
                _rt.sys.stdout.write(
                    json_output.event_line({"response": _rt._LAST_HEADLESS_RESPONSE})
                )
                _rt.sys.stdout.flush()
            return _finish("exit")
        if session_summary_saved:
            session_ui.print(
                "[info][Memory][/info] Session summary already saved; "
                "no new prompts since."
            )
        else:
            await _rt._summarize_and_save_session(
                _rt.console,
                memory,
                llm,
                session_id,
                _rt._history_with_summary(context_summary, chat_history),
                provider_type,
                model_name=selected_model,
            )
        _metrics.close()
        session_ui.close()
        _rt._print_session_statistics()
        return _finish("exit")
    if _footer_action == "switch":
        session_ui.print("[info][Info] Returning to model selection...[/info]")
        session_ui.close()
        model_selection_failed = True
        return _finish("switch")
    if not user_input:
        return _finish("continue")

    return _finish("proceed")
