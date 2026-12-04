# ruff: noqa: F401, F821, I001
# ruff: noqa: F821, I001
import asyncio
import contextlib
import hashlib
import json
import logging
import re
import sqlite3
import sys
import time
import uuid
from typing import Any
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from prompt_toolkit.history import InMemoryHistory
from rich.table import Table
from . import capabilities as capability_packs
from ui import json_output
from . import runtime_f_integration as f_integration
from ui.chat_ui import ChatTranscript
from ui.markup import citation_line, plan_line, verification_line

from config import (
    CODE_OUTPUT_ROOT,
    CONTEXT_COMPACTION_THRESHOLD,
    CONTEXT_KEEP_RECENT_MESSAGES,
    CONTEXT_SUMMARY_CHARS,
    ENABLE_WEB_RESEARCH,
    MAX_CONTEXT_TOKENS,
    MAX_HISTORY_MESSAGES,
    MAX_OUTPUT_TOKENS,
    MAX_TASK_SECONDS,
    MAX_TOOL_CALLS,
    MAX_TOOL_ITERATIONS,
    MAX_TOOL_OUTPUT_CHARS,
    PREFERRED_MODEL,  # noqa: F401 - re-exported for monkeypatch/test compatibility
    PROJECT_INSTRUCTIONS_FILE,
    RAG_AUTO_REFRESH_SECONDS,
    RAG_DOCUMENTS_ONLY,
    RAG_INDEX_PATH,
    GROUPED_HELP,
    SHOW_TURN_DIVIDER,
    SHOW_TURN_STATS,
    SHOW_WELCOME_SCREEN,
    SYSTEM_PROMPT,
)
from core.events import Event, get_event_bus
from rag.citations import format_retrieved_citations
from utils.run_logging import RUN_LOGGER, log_event
from sandbox import SandboxManager
from .compaction import (
    compact_history,
    compact_loop_messages,
    message_text,
    messages_tokens,
    needs_history_compaction,
    summary_system_message,
)
from .context.context_engine import (
    ContextEngine,
    is_enabled as context_engine_is_enabled,
)
from .context.context_turn import build_turn_prompt, rag_budget_for, start_turn_context
from .context.context_runtime import prepare_context_request
from .context.context_telemetry import (
    build_runtime_context_report,
    log_context_allocation,
)
from .context.context_engine import plan_turn_compaction
from .console import console
from .commands import mission_runtime as _mission_runtime
from .commands.mission_runtime import mission_slash_command as _mission_slash_command
from .session.session_orchestration import (
    confirm_provider_selection as _confirm_provider_selection,
    finalize_selected_rag as _finalize_selected_rag,
    start_chat_surface as _start_chat_surface,
)
from .steering_session import begin_steering_turn
from .memory_context import (
    _build_learned_context,
    _build_relevant_episode_context,
    _is_coding_guidance_request,
    _load_task,
    _retrieve_rag_documents,
    _save_turn_messages,
    build_rag_context,
)
from .permissions import (
    coding_allows_command_network as _coding_allows_command_network,
)
from .permissions import (
    coding_permission_mode as _coding_permission_mode,
)
from .permissions import (
    coding_uses_isolated_copy as _coding_uses_isolated_copy,
)
from .prompt_prefix import build_system_messages, project_instructions
from .prompts import (
    calculate_prompt_budgets,
    estimate_context_window,
)
from .prompts import (
    current_datetime_context as _current_datetime_context,
)
from .providers.provider_fallback import (
    _bind_tools,
    _invoke_initial_model_with_fallback,
)
from .providers import (
    online_request_failure as _online_request_failure,
)
from .session.session_state import SESSION_STATS as _SESSION_STATS
from .session.session_summary import (
    _acknowledge_interrupt,
    _history_with_summary,
    _print_context_state,
    _print_session_statistics,
    _summarize_and_save_session,
)
from .session.session_types import ProviderPreference, SessionRuntime
from .streaming import (
    _invoke_with_status,
    _visible_chunk_text,
)
from .task_commands import (
    _approved_coding_task_scope,
)
from .task_lease import (
    TASK_LEASE_SECONDS,
)
from .undo import undo_last_turn
from . import command_dispatch  # noqa: F401
from . import provider_selection  # noqa: F401

_DEFAULT_CHOOSE_PROVIDER = provider_selection._choose_provider


def _resolve_choose_provider():
    """Return the provider chooser, honoring either runtime monkeypatch target."""
    from . import runtime as _rt

    runtime_chooser = getattr(_rt, "_choose_provider", None)
    selection_chooser = getattr(provider_selection, "_choose_provider", None)
    if runtime_chooser is not None and runtime_chooser is not _DEFAULT_CHOOSE_PROVIDER:
        return runtime_chooser
    if selection_chooser is not None:
        return selection_chooser
    return _DEFAULT_CHOOSE_PROVIDER


async def _store_turn_output(
    *,
    response,
    session_ui,
    chat_transcript,
    retrieved_citations,
    active_code_workspace,
    cleanup_code_task,
    memory,
    session_id,
    user_input,
    turn_id,
    chat_history,
    chat_screen=None,
) -> str:
    """Print, verify and persist the assistant output of one completed turn."""
    from . import runtime as _rt

    content = response.content
    full_output_content = (
        _rt._visible_chunk_text(content)
        if isinstance(content, list)
        else str(content or "")
    )
    if not isinstance(response, _rt.AIMessageChunk):
        chat_transcript.add_message("assistant", full_output_content, echo=False)
    # One render of the whole reply: slicing it into 120-character chunks
    # rendered every slice as its own Markdown document, which broke tables
    # and code fences that straddled a boundary. A streamed response may have
    # produced no visible text, so always hand the final content to the screen
    # and let it decide whether the stream already covers it.
    if full_output_content:
        if chat_screen is not None:
            finalize = getattr(chat_screen, "finalize_assistant", None)
            if finalize is not None:
                finalize(full_output_content)
            elif not getattr(chat_screen, "streamed_assistant", False):
                chat_screen.add_assistant(full_output_content)
        elif not isinstance(response, _rt.AIMessageChunk):
            chat_transcript.stream_chunk("assistant", full_output_content)
            chat_transcript.stream_chunk("assistant", "\n", markdown=False)
    elif not full_output_content and not getattr(response, "tool_calls", None):
        session_ui.print_markup(
            "[warning]The model returned no visible response text.[/warning]"
        )
    if retrieved_citations:
        session_ui.print_markup("[bold info][Retrieved Sources][/bold info]")
        for citation in retrieved_citations:
            session_ui.print_markup(_rt.citation_line(citation))
    if active_code_workspace is not None:
        verification = cleanup_code_task(finalize=True)
        session_ui.print_markup(_rt.verification_line(verification))
        full_output_content += f"\n\n[Code task verification]\n{verification}"
    await _rt.asyncio.to_thread(
        _rt._save_turn_messages,
        memory,
        session_id,
        user_input,
        full_output_content,
        turn_id,
    )
    _tool_context = _rt.get_tool_context()
    _tool_context.turn_id = None
    _rt.set_tool_context(_tool_context)
    chat_history.append(_rt.HumanMessage(content=user_input))
    stored_output = (
        full_output_content[: _rt.MAX_CONTEXT_TOKENS * 4] + "\n[truncated for memory]"
        if len(full_output_content) > _rt.MAX_CONTEXT_TOKENS * 4
        else full_output_content
    )
    chat_history.append(_rt.AIMessage(content=stored_output))
    return full_output_content


from . import thinking_availability as _ta  # noqa: E402

_is_thinking_command_blocked = _ta.is_thinking_command_blocked
_thinking_commands_disabled_for = _ta.thinking_commands_disabled_for


async def _run_agent_cli_session(
    *,
    verbose_startup: bool = False,
    resume_session: str | None = None,
    continue_session: bool = False,
    prompt: str | None = None,
    output: str = "text",
    permission_mode: str | None = None,
    non_interactive: bool = False,
    interactive: bool = True,
    input_provider=None,
):
    from . import runtime as _rt

    setup = await _rt._prepare_session(
        verbose_startup=verbose_startup,
        resume_session=resume_session,
        continue_session=continue_session,
        non_interactive=non_interactive,
        interactive=interactive,
        input_provider=input_provider,
        permission_mode=permission_mode,
    )
    if setup is None:
        return
    _tc = _rt.get_tool_context()
    _tc.interactive = interactive
    _rt.set_tool_context(_tc)
    memory = setup.memory
    local_runtimes = setup.local_runtimes
    isolation_warning = setup.isolation_warning
    vectorstore = setup.vectorstore
    docs_input = setup.docs_input
    is_rag_active = setup.is_rag_active
    rag_signature = setup.rag_signature
    rag_last_check = setup.rag_last_check
    rag_task = setup.rag_task
    skills_folder_input = setup.skills_folder_input
    loaded_skills = setup.loaded_skills
    custom_slash_commands = _rt.load_custom_slash_commands(_rt.SandboxManager.get_root())
    mode_label = setup.mode_label
    session_id = setup.session_id
    network_consent_state = setup.network_consent_state
    thinking_enabled = setup.thinking_enabled
    thinking_effort = setup.thinking_effort
    permission_mode = setup.permission_mode
    provider_preference = _rt.ProviderPreference()
    while True:
        choose_provider = _resolve_choose_provider()
        selection = await choose_provider(
            verbose_startup=verbose_startup,
            preference=provider_preference,
            memory=memory,
            local_runtimes=local_runtimes,
            isolation_warning=isolation_warning,
            thinking_enabled=thinking_enabled,
            thinking_effort=thinking_effort,
            permission_mode=permission_mode,
            loaded_skills=loaded_skills,
            mode_label=mode_label,
            is_rag_active=is_rag_active,
            vectorstore=vectorstore,
            session_id=session_id,
            skills_folder_input=skills_folder_input,
            docs_input=docs_input,
            non_interactive=non_interactive,
            interactive=interactive,
            input_provider=input_provider,
            configuration=setup.configuration,
        )
        if selection is None:
            if provider_preference.exit_requested:
                return
            if non_interactive:
                _rt.get_event_bus().subscribe(_rt.Event, _rt.json_output.emit_event)
                return
            continue
        (
            vectorstore,
            is_rag_active,
            rag_signature,
            rag_last_check,
            rag_task,
        ) = await _rt._finalize_selected_rag(
            selection=selection,
            rag_task=rag_task,
            docs_input=docs_input,
            vectorstore=vectorstore,
            is_rag_active=is_rag_active,
            rag_signature=rag_signature,
            rag_last_check=rag_last_check,
        )
        confirmed = await _rt._confirm_provider_selection(
            configuration=setup.configuration,
            selection=selection,
            permission_mode=permission_mode,
            rag_path=docs_input,
            rag_active=is_rag_active,
            session_id=session_id,
            input_provider=input_provider,
        )
        if confirmed is None:
            return "reconfigure"
        (
            provider_label,
            provider_type,
            selected_model,
            capabilities,
            llm,
            llm_with_tools,
            tools_list,
        ) = confirmed
        selected_local_runtime = selection.selected_local_runtime
        include_private_context = selection.include_private_context
        startup_memory_context = selection.startup_memory_context
        chat_history = selection.chat_history
        context_summary = selection.context_summary
        session_summary_saved = selection.session_summary_saved
        available_models = selection.available_models
        online_selection = provider_preference.online_selection
        model_selection_failed = False
        active_code_workspace: _rt.CodeTaskWorkspace | None = None
        previous_workspace_root = _rt.SandboxManager.get_root()
        base_tools_list = list(tools_list)
        planning_mode_persistent = False
        coding_mode_armed = False
        selected_skill_key: str | None = None
        pending_folder_context = ""
        pending_folder_context_files: tuple[str, ...] = ()
        pending_folder_context_bytes = 0
        cli_input_history = _rt.InMemoryHistory()
        last_user_request = ""

        def clear_context_after_data_reset(scopes: frozenset[str]) -> None:
            nonlocal chat_history, context_summary, startup_memory_context
            nonlocal session_summary_saved
            if "sqlite" in scopes:
                chat_history = []
                context_summary = ""
                startup_memory_context = ""
                session_summary_saved = False

        # see the current llm/capabilities after a mid-session model switch, so its
        # late binding of loop-assigned names (B023) is intentional.
        def cleanup_code_task(*, finalize: bool) -> str | None:
            nonlocal active_code_workspace, tools_list, llm_with_tools
            if active_code_workspace is None:
                return None
            result = active_code_workspace.finalize() if finalize else None
            from code_tasks.code_task_runtime import (
                record_code_task_validation,
                restore_code_task_environment,
            )

            record_code_task_validation(
                memory=memory,
                console=_rt.console,
                result=result,
            )
            tools_list, llm_with_tools = restore_code_task_environment(
                memory=memory,
                console=_rt.console,
                previous_workspace_root=previous_workspace_root,  # noqa: B023
                base_tools_list=base_tools_list,  # noqa: B023
                capabilities=capabilities,  # noqa: B023
                llm=llm,  # noqa: B023
                bind_tools=_rt._bind_tools,
            )
            active_code_workspace = None
            return result

        SessionRuntime(
            memory=memory,
            capabilities=capabilities,
            llm=selection.llm,
            tools=selection.tools_list,
            permission_mode=permission_mode,
            console=_rt.console,
            session_id=session_id,
            provider=selection.provider_type,
        )
        session_ui, chat_screen = _rt._start_chat_surface(
            setup=setup,
            selection=selection,
            console=_rt.console,
            model=selected_model,
            permission=permission_mode,
            provider=provider_label,
            thinking_enabled=thinking_enabled,
            thinking_effort=thinking_effort,
            skills=loaded_skills,
            capabilities=capabilities,
            rag_active=is_rag_active,
            input_history=cli_input_history,
            non_interactive=non_interactive,
            llm=llm,
            show_welcome=_rt.SHOW_WELCOME_SCREEN,
        )
        _local_model_has_answered = False
        _pending_user_input = None
        _steering_channel = None
        try:
            while True:
                try:
                    if _pending_user_input is not None:
                        user_input = _pending_user_input
                        _pending_user_input = None
                    elif non_interactive:
                        user_input = (prompt or "").strip() or "exit"
                        prompt = None
                    else:
                        # A pre-turn failure can leave the previous turn's
                        # steering reader alive.  Stop it before the screen
                        # takes stdin back, or it consumes the next prompt.
                        if _steering_channel is not None:
                            _steering_channel.stop()
                        session_ui._footer.stop()
                        if _rt.SHOW_TURN_DIVIDER and chat_screen is None:
                            session_ui.console.rule(style="dim")
                        if chat_screen is not None and hasattr(
                            chat_screen, "read_line"
                        ):
                            user_input = (await chat_screen.read_line()).strip()
                            if user_input:
                                chat_screen.add_user(user_input)
                        else:
                            user_input = (
                                await _rt.prompt_user_input(
                                    _rt.console,
                                    _rt.SandboxManager.get_root(),
                                    prompt_message="User: ",
                                    skills=loaded_skills,
                                    history=cli_input_history,
                                    bottom_toolbar=(
                                        None
                                        if chat_screen is not None
                                        else session_ui.ribbon_text()
                                    ),
                                )
                            ).strip()
                    if not non_interactive:
                        session_ui._footer.start()
                        session_ui._footer.update(session_ui._current_state())
                except KeyboardInterrupt, EOFError, _rt.asyncio.CancelledError:
                    _rt._acknowledge_interrupt()
                    user_input = "exit"
                    if not non_interactive:
                        session_ui._footer.start()
                        session_ui._footer.update(session_ui._current_state())
                _custom_command_name = ""
                if user_input.startswith("/"):
                    _custom_command_name = user_input.split(None, 1)[0].lower()
                if _custom_command_name in custom_slash_commands:
                    _custom_command_args = user_input[
                        len(_custom_command_name) :
                    ].strip()
                    _custom_command_content = custom_slash_commands[
                        _custom_command_name
                    ]
                    if _custom_command_args:
                        _custom_command_content = (
                            _custom_command_content
                            + "\n\nArguments: "
                            + _custom_command_args
                        )
                    user_input = _custom_command_content
                    _rt.console.print(
                        f"[info][Command][/info] Running {_custom_command_name}"
                    )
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
                    continue
                from .command_dispatch import handle_scroll_command
                from .interactive import resolve_footer_command

                _footer_action = resolve_footer_command(user_input)
                if _footer_action == "scroll" and _rt.handle_scroll_command(
                    user_input, chat_screen=chat_screen, session_ui=session_ui
                ):
                    continue
                if _footer_action == "help":
                    from .commands.help import print_help

                    print_help(
                        session_ui,
                        grouped=_rt.GROUPED_HELP,
                        non_interactive=non_interactive,
                        console=_rt.console,
                    )
                    continue
                _mission_input = _rt._mission_slash_command(
                    user_input, memory, session_id, session_ui
                )
                if _mission_input is None:
                    continue
                user_input = _mission_input
                if user_input.lower() == "/doctor":
                    _rt._run_doctor_command(
                        session_ui=session_ui, non_interactive=non_interactive
                    )
                    continue
                if user_input.lower() == "/context":
                    if not pending_folder_context:
                        session_ui.print(
                            "[info][Context][/info] No folder context is queued."
                        )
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
                    continue
                if user_input.lower() in {
                    "/context report",
                    "/context stats",
                    "/context usage",
                }:
                    from .context.context_telemetry import print_context_usage

                    print_context_usage(
                        _rt._CONTEXT_REPORT_STATE.get("value", {}) or {},
                        session_ui.print,
                        console=session_ui.console,
                    )
                    continue
                from .providers.provider_report import handle_provider_command

                if handle_provider_command(user_input, session_ui.print):
                    continue
                if user_input.lower() == "/context clear":
                    pending_folder_context = ""
                    pending_folder_context_files = ()
                    pending_folder_context_bytes = 0
                    session_ui.print(
                        "[success][Context][/success] Queued context cleared."
                    )
                    continue
                if user_input.lower().startswith("/context "):
                    session_ui.print(
                        "[warning][Context][/warning] Use `/context` to review "
                        "queued files or `/context clear` to remove them."
                    )
                    continue
                if _footer_action == "status":
                    from .commands.status import print_session_status

                    print_session_status(
                        session_ui,
                        provider_type,
                        (
                            selected_local_runtime.name
                            if selected_local_runtime is not None
                            else ""
                        ),
                        selected_model,
                        permission_mode,
                        str(_rt.SandboxManager.get_root()),
                        (
                            f"active — {docs_input}"
                            if vectorstore and docs_input
                            else "inactive"
                        ),
                        bool(pending_folder_context),
                        len(pending_folder_context_files),
                        pending_folder_context_bytes,
                        _rt._CONTEXT_REPORT_STATE.get("value") or {},
                        network_consent_state,
                    )
                    continue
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
                        if chat_screen is not None and hasattr(
                            chat_screen, "reset_with_banner"
                        ):
                            chat_screen.reset_with_banner()
                    session_ui.print(undo_outcome.message)
                    continue
                lowered_input = user_input.strip().lower()
                if (
                    lowered_input == "/expand"
                    or lowered_input == "/last"
                    or lowered_input.startswith("/last ")
                ):
                    from . import tool_display as _tool_display

                    result_index = -1
                    parts = user_input.split()
                    if len(parts) > 1:
                        try:
                            result_index = int(parts[1])
                        except ValueError:
                            session_ui.print(
                                "[warning][Last][/warning] Usage: `/last [N]` "
                                "where N selects a recent tool result."
                            )
                            continue
                    if len(parts) > 1:
                        expanded = _tool_display.expand_last_tool_result(result_index)
                    else:
                        expanded = _tool_display.expand_last_tool_result()
                    if expanded is None:
                        session_ui.print(
                            "[warning][Last][/warning] No tool output to expand."
                        )
                    else:
                        session_ui.print(expanded)
                    continue
                if user_input.lower() == "/add" or user_input.lower().startswith(
                    "/add "
                ):
                    folder_argument = user_input[len("/add") :].strip()
                    if not folder_argument:
                        session_ui.print(
                            "[warning][Context][/warning] Usage: "
                            "`/add <workspace-relative-folder>`."
                        )
                        continue
                    try:
                        (
                            pending_folder_context,
                            pending_folder_context_files,
                            folder_context_bytes,
                        ) = _rt.include_folder_context(folder_argument)
                        pending_folder_context_bytes = folder_context_bytes
                    except (OSError, ValueError) as exc:
                        session_ui.print(f"[error][Folder context error] {exc}[/error]")
                        continue
                    session_ui.print(
                        "[success][Context][/success] Added "
                        f"{len(pending_folder_context_files)} file(s) "
                        f"({folder_context_bytes} bytes) from that folder to the "
                        "next request only. A new `/add` replaces previously "
                        "queued folder context."
                    )
                    continue
                if user_input.lower() == "/maintenance":
                    from .commands import maintenance as _maintenance_command

                    vectorstore = await _maintenance_command.handle_maintenance_command(
                        memory=memory,
                        llm=llm,
                        allow_model_episode_context=include_private_context,
                        local_model_suggestions_allowed=provider_type == "local",
                        rag_docs_path=docs_input or None,
                        vectorstore=vectorstore,
                        on_data_reset=clear_context_after_data_reset,
                    )
                    continue
                if user_input.lower() in {"/plan", "/plan on"}:
                    from .commands import plan as _plan_command

                    planning_mode_persistent = _plan_command.handle_plan_command(
                        user_input, planning_mode_persistent, session_ui
                    )
                    continue
                if user_input.lower() == "/plan off":
                    from .commands import plan as _plan_command

                    planning_mode_persistent = _plan_command.handle_plan_command(
                        user_input, planning_mode_persistent, session_ui
                    )
                    continue
                if user_input.lower() == "/code":
                    from .commands import plan as _plan_command

                    coding_mode_armed = _plan_command.handle_code_command(session_ui)
                    continue
                if user_input.lower() == "/skills" or user_input.lower().startswith(
                    "/skills "
                ):
                    from .commands import skills as _skills_command

                    selected_skill_key, loaded_skills = (
                        _skills_command.handle_skills_command(
                            user_input, loaded_skills, selected_skill_key, session_ui
                        )
                    )
                    continue
                if user_input.lower() == "/tasks":
                    from .commands import tasks as _tasks_command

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
                        continue
                    if approved_task_id is None:
                        continue
                    approved_task = await _rt._load_task(memory, approved_task_id)
                    if not (
                        approved_task
                        and approved_task["status"] == "active"
                        and approved_task["approved_revision"]
                        == approved_task["revision"]
                        and approved_task["approved_digest"] == approved_task["digest"]
                    ):
                        session_ui.print(
                            "[warning][Task not started][/warning] The task is no "
                            "longer active with current approval; no execution "
                            "was started. Review it with `/tasks`."
                        )
                        continue
                    _pending_user_input = approved_task["goal"]
                    session_ui.print(
                        "[success][Task started][/success] Continuing with the "
                        "approved plan automatically; no need to repeat the "
                        "request. Enter `pause` via `/tasks` to stop it."
                    )
                    continue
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
                    continue
                if _rt._is_thinking_command_blocked(user_input, capabilities):
                    session_ui.print(
                        f"[warning]'{user_input.lower()}' is disabled: the active provider's API does not support changing thinking status or effort.[/warning]"
                    )
                    continue
                if _footer_action == "thinking" and user_input in {
                    "/thinking on",
                    "/thinking off",
                    "/think on",
                    "/think off",
                }:
                    from .commands import think as _think_command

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
                    continue

                if _footer_action == "effort":
                    parts = user_input.lower().split()
                    if len(parts) != 2 or parts[1] not in {"low", "medium", "high"}:
                        session_ui.print(
                            "[warning]Usage: /effort low|medium|high[/warning]"
                        )
                        continue
                    thinking_effort = parts[1]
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
                    continue
                if user_input.lower() == "/think-status":
                    from .commands import think as _think_command

                    _think_command.handle_think_status(
                        selected_model=selected_model,
                        thinking_enabled=thinking_enabled,
                        thinking_effort=thinking_effort,
                        capabilities=capabilities,
                        session_ui=session_ui,
                    )
                    continue
                if user_input.lower() == "/hardware-status":
                    from .commands import think as _think_command

                    _think_command.handle_hardware_status(
                        provider_type=provider_type,
                        selected_local_runtime=selected_local_runtime,
                        session_ui=session_ui,
                    )
                    continue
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
                    continue
                if user_input.lower() == "/compact":
                    if not chat_history:
                        session_ui.print(
                            "[info][Context][/info] Nothing to compact yet."
                        )
                        continue
                    chat_history, context_summary = await _rt.compact_history(
                        llm,
                        chat_history,
                        context_summary,
                        keep_recent=0,
                        max_chars=_rt.CONTEXT_SUMMARY_CHARS,
                        source_token_limit=max(200, _rt.MAX_CONTEXT_TOKENS // 4),
                        notify=lambda text, sui=session_ui: sui.print(
                            f"[info][Context][/info] {text}"
                        ),
                        model_name=selected_model,
                    )
                    session_ui.print(
                        "[success][Context][/success] Compacted into a working summary "
                        f"({len(context_summary)} chars); {len(chat_history)} message(s) kept verbatim."
                    )
                    continue
                if _footer_action == "exit":
                    if non_interactive:
                        if output == "json":
                            _rt.sys.stdout.write(
                                _rt.json.dumps({"response": _rt._LAST_HEADLESS_RESPONSE}) + "\n"
                            )
                            _rt.sys.stdout.flush()
                        return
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
                    session_ui.close()
                    _rt._print_session_statistics()
                    return
                if _footer_action == "switch":
                    session_ui.print(
                        "[info][Info] Returning to model selection...[/info]"
                    )
                    model_selection_failed = True
                    break
                if not user_input:
                    continue
                turn_permission_mode = permission_mode
                planning_only = planning_mode_persistent
                _acs = _rt._approved_coding_task_scope(memory)
                coding_task_requested = coding_mode_armed or _acs is not None
                if planning_only:
                    active_task_id = _rt.get_tool_context().task_id
                    active_task = await _rt._load_task(memory, active_task_id)
                    if (
                        active_task
                        and active_task["status"] == "active"
                        and active_task.get("approved_revision")
                        == active_task.get("revision")
                        and active_task.get("approved_digest")
                        == active_task.get("digest")
                    ):
                        planning_only = False
                planning_mode_persistent = planning_only
                coding_mode_armed = False
                planning_research_citations: list[str] = []
                _rt.clear_schema_reads()
                if planning_only:
                    if capabilities["tools"] is False:
                        try:
                            from .text_planning import create_text_plan

                            create_text_plan(
                                memory, session_id, user_input, llm, _rt.console
                            )
                        except Exception as exc:  # noqa: BLE001 - text planning is optional; report failure
                            session_ui.print(
                                "[error]Text planning failed: "
                                f"{type(exc).__name__}: {exc}[/error]"
                            )
                        continue
                    planner_names = {
                        "read_table_schema",
                        "create_task_plan",
                        "inspect_task_plan",
                        "revise_task_plan",
                        "read_local_file",
                        "list_directory",
                        "search_workspace_files",
                        "search_workspace_text",
                        "search_workspace_symbols",
                        "inspect_workspace_git",
                        "ask_user",
                    }
                    if _rt.ENABLE_WEB_RESEARCH:
                        planner_names.add("web_search")
                        planner_names.add("fetch_webpage")
                    tools_list = [
                        tool for tool in base_tools_list if tool.name in planner_names
                    ]
                    if not tools_list:
                        session_ui.print(
                            "[warning]Planner tools are unavailable. Select Local "
                            "or explicitly enable local-context sharing for this "
                            "Online session.[/warning]"
                        )
                        continue
                    try:
                        llm_with_tools = _rt._bind_tools(llm, tools_list)
                    except Exception as exc:  # noqa: BLE001 - bind_tools errors depend on the model; abort only this turn
                        session_ui.print(
                            f"[error]Could not bind planner tools "
                            f"({type(exc).__name__}); no task was planned.[/error]"
                        )
                        tools_list = list(base_tools_list)
                        continue
                elif (
                    active_code_workspace is None and capabilities["tools"] is not False
                ):
                    tools_list = _rt.capability_packs.filter_tools_list(
                        base_tools_list, user_input
                    )
                    try:
                        llm_with_tools = _rt._bind_tools(llm, tools_list)
                    except Exception as exc:  # noqa: BLE001 - bind_tools errors depend on the model; continue without tools
                        session_ui.print(
                            f"[warning]Could not bind the session tools "
                            f"({type(exc).__name__}); continuing without tool calls.[/warning]"
                        )
                        llm_with_tools = llm
                try:
                    user_input, attached_file_context = _rt.include_file_context(user_input)
                except (OSError, ValueError) as exc:
                    session_ui.print(f"[error][File context error] {exc}[/error]")
                    continue
                if pending_folder_context:
                    attached_file_context = "\n\n".join(
                        part
                        for part in (
                            pending_folder_context,
                            attached_file_context,
                        )
                        if part
                    )
                    pending_folder_context = ""
                    pending_folder_context_files = ()
                    pending_folder_context_bytes = 0
                if attached_file_context and not user_input:
                    user_input = "Use the attached file context to answer my request."
                _rt.clear_captured_images()
                code_related_request = _rt._is_coding_guidance_request(user_input)
                if coding_task_requested and not planning_only:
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
                        continue
                    access_level = approved_coding_scope["access_level"]
                    turn_permission_mode = _rt._coding_permission_mode(access_level)
                    if isolation_warning:
                        session_ui.print(
                            "[error][Code task unavailable][/error] Isolated project "
                            f"execution is disabled on this host: {isolation_warning}"
                        )
                        continue
                    if (
                        provider_type == "online"
                        and not online_selection["allow_tools"]
                    ):
                        session_ui.print(
                            "[error]This online session has local tool access disabled. "
                            "Select Local or explicitly enable tools in a new Online session "
                            "to run a code task.[/error]"
                        )
                        continue
                    if capabilities["tools"] is False:
                        session_ui.print(
                            "[error]The selected model cannot call tools, so it cannot "
                            "safely execute this code task.[/error]"
                        )
                        continue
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
                                "network_access": _rt._coding_allows_command_network(
                                    access_level
                                ),
                            },
                            lease_seconds=_rt.TASK_LEASE_SECONDS,
                        )
                    except (ValueError, _rt.sqlite3.Error, OSError) as exc:
                        session_ui.print(
                            "[error][Task journal error] No code workspace was "
                            f"created because action intent could not be saved: {exc}[/error]"
                        )
                        continue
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
                                owner_id=getattr(
                                    _tool_context, "runtime_owner_id", None
                                ),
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
                        continue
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
                        continue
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
                active_skill = None
                if selected_skill_key:
                    if not include_private_context:
                        session_ui.print(
                            "[warning][Skills][/warning] The selected skill was not "
                            "sent because this session does not permit private "
                            "local context sharing."
                        )
                    else:
                        active_skill = loaded_skills.get(selected_skill_key)
                        if active_skill is None:
                            session_ui.print(
                                "[warning][Skills][/warning] The selected skill is "
                                "no longer available; use `/skills` to choose "
                                "another one."
                            )
                    selected_skill_key = None
                elif loaded_skills and include_private_context:
                    skill_embedder = (
                        getattr(vectorstore, "embeddings", None)
                        if vectorstore is not None
                        else None
                    )
                    if skill_embedder is not None:
                        from skills import match_skill_by_relevancy

                        active_skill = await _rt.asyncio.to_thread(
                            _rt.match_skill_by_relevancy,
                            user_input,
                            loaded_skills,
                            skill_embedder,
                        )
                    else:
                        from skills import match_skill_by_relevancy

                        active_skill = _rt.match_skill_by_relevancy(
                            user_input, loaded_skills
                        )
                enforce_tool_call_limits = (
                    provider_type == "online"
                    and online_selection is not None
                    and online_selection.get("enforce_tool_call_limits", False)
                )
                tool_iteration_limit = (
                    min(
                        _rt.MAX_TOOL_ITERATIONS,
                        active_skill.max_iterations
                        if active_skill
                        else _rt.MAX_TOOL_ITERATIONS,
                    )
                    if enforce_tool_call_limits
                    else None
                )
                tool_call_limit = _rt.MAX_TOOL_CALLS if enforce_tool_call_limits else None
                if active_skill:
                    skill_budget = (
                        f"{tool_iteration_limit} tool rounds"
                        if tool_iteration_limit is not None
                        else "uncapped tool rounds"
                    )
                    session_ui.print(
                        f"[magenta][Skill Active][/magenta] "
                        f"{active_skill.name} ({skill_budget})"
                    )
                status_message = (
                    f"Model thinking is active (effort: {thinking_effort}; "
                    "reasoning is private and not displayed)..."
                    if thinking_enabled and capabilities["thinking"] is True
                    else "Processing your request and generating a response..."
                )
                context_text = ""
                retrieved_citations = []
                # Episode search and learned-preference lookups scan SQLite;
                # keep them off the event loop so streaming and the live
                # overlay stay responsive (J10, 13.8).
                relevant_episodes = (
                    await _rt.asyncio.to_thread(
                        _rt._build_relevant_episode_context, memory, user_input
                    )
                    if include_private_context
                    else ""
                )
                learned_task_type = (
                    "coding"
                    if code_related_request
                    else "research"
                    if _rt.re.search(
                        r"\b(research|web|online|current information|sources?)\b",
                        user_input,
                        _rt.re.IGNORECASE,
                    )
                    else "other"
                )
                if include_private_context:
                    selected_task = (
                        await _rt.asyncio.to_thread(
                            memory.get_task, _rt.get_tool_context().task_id
                        )
                        if _rt.get_tool_context().task_id
                        else None
                    )
                    if selected_task and selected_task["status"] == "active":
                        learned_task_type = selected_task["task_type"]
                learned_context = (
                    await _rt.asyncio.to_thread(
                        _rt._build_learned_context, memory, learned_task_type
                    )
                    if include_private_context
                    else ""
                )
                episodic_context = "\n\n".join(
                    part
                    for part in (
                        startup_memory_context,
                        (
                            "Relevant prior task episodes (historical evidence, "
                            "not current verification):\n" + relevant_episodes
                            if relevant_episodes
                            else ""
                        ),
                        (
                            "User-confirmed learned preferences (current instructions "
                            "take precedence):\n" + learned_context
                            if learned_context
                            else ""
                        ),
                    )
                    if part
                )
                if (
                    vectorstore
                    and docs_input
                    and _rt.RAG_AUTO_REFRESH_SECONDS
                    and _rt.time.monotonic() - rag_last_check >= _rt.RAG_AUTO_REFRESH_SECONDS
                ):
                    rag_last_check = _rt.time.monotonic()
                    try:
                        current_signature = _rt.knowledge_base_signature(docs_input)
                        if current_signature != rag_signature:
                            session_ui.print(
                                "[info][RAG][/info] Knowledge-base changes detected; "
                                "updating the index..."
                            )
                            refresh_started = _rt.time.monotonic()
                            with _rt.console.status(
                                "[bold info]Refreshing local knowledge index...[/bold info]"
                            ):
                                refreshed = await _rt.asyncio.to_thread(
                                    _rt.initialize_knowledge_base,
                                    docs_input,
                                    index_path=_rt.RAG_INDEX_PATH,
                                )
                            refresh_elapsed = _rt.time.monotonic() - refresh_started
                            if refresh_elapsed >= 2:
                                session_ui.print(
                                    f"[dim][Completed][/dim] RAG refresh in "
                                    f"{refresh_elapsed:.1f}s."
                                )
                            if refreshed is not None:
                                vectorstore = refreshed
                                rag_signature = current_signature
                                session_ui.print(
                                    "[success][RAG][/success] Index updated."
                                )
                            else:
                                session_ui.print(
                                    "[warning][RAG] Update failed; keeping the "
                                    "previous index.[/warning]"
                                )
                    except Exception as exc:  # noqa: BLE001 - reindex failures come from Chroma/embeddings; keep the old index
                        reference_id = _rt.uuid.uuid4().hex[:8]
                        session_ui.print(
                            f"[warning][RAG] Auto-update skipped "
                            f"({type(exc).__name__}; reference {reference_id}). "
                            "Check the configured documents path and retry "
                            "through `/maintenance` → `rag reindex`.[/warning]"
                        )
                        _rt.log_event(
                            _rt.RUN_LOGGER,
                            "rag.refresh_failed",
                            level=_rt.logging.ERROR,
                            reference_id=reference_id,
                            error_type=type(exc).__name__,
                            exc_info=True,
                        )
                (
                    effective_context,
                    _output_ceiling,
                    _context_engine,
                    _context_allocation,
                ) = _rt.start_turn_context(
                    provider_type,
                    selected_local_runtime,
                    selected_model,
                    capabilities,
                    user_input,
                    max_context_tokens=_rt.MAX_CONTEXT_TOKENS,
                    max_output_tokens=_rt.MAX_OUTPUT_TOKENS,
                )
                if vectorstore and include_private_context:
                    rag_search_started = _rt.time.monotonic()
                    try:
                        with _rt.console.status(
                            "[bold info]Searching local knowledge...[/bold info]"
                        ):
                            _rag_budget = _rt.rag_budget_for(_context_allocation)
                            relevant_docs = await _rt._retrieve_rag_documents(
                                vectorstore,
                                user_input,
                                include_coding_guidance=code_related_request,
                                budget_tokens=_rag_budget,
                            )
                        rag_search_elapsed = _rt.time.monotonic() - rag_search_started
                        if rag_search_elapsed >= 2:
                            session_ui.print(
                                f"[dim][Completed][/dim] Local search in "
                                f"{rag_search_elapsed:.1f}s."
                            )
                        if relevant_docs:
                            context_text, relevant_docs = _rt.build_rag_context(
                                relevant_docs, _rag_budget
                            )
                            retrieved_citations = _rt.format_retrieved_citations(
                                relevant_docs
                            )
                            session_ui.print(
                                f"[info][RAG State][/info] Retrieved {len(relevant_docs)} document/episodic chunks."
                            )
                        elif _rt.RAG_DOCUMENTS_ONLY:
                            context_text = "No relevant documents were found. Answer that the information is not in the provided documents."
                    except Exception as exc:  # noqa: BLE001 - retrieval failures come from Chroma/embeddings; use no context
                        reference_id = _rt.uuid.uuid4().hex[:8]
                        session_ui.print(
                            "[warning][RAG][/warning] Local search failed; "
                            "continuing without retrieved documents "
                            f"(reference {reference_id}). Check the local index "
                            "and configured embedding runtime."
                        )
                        _rt.log_event(
                            _rt.RUN_LOGGER,
                            "rag.search_failed",
                            level=_rt.logging.ERROR,
                            reference_id=reference_id,
                            error_type=type(exc).__name__,
                            exc_info=True,
                        )
                    finally:
                        _rt.log_event(
                            _rt.RUN_LOGGER,
                            "rag.search_finished",
                            elapsed_seconds=round(
                                _rt.time.monotonic() - rag_search_started,
                                3,
                            ),
                        )
                if attached_file_context:
                    context_text = "\n\n".join(
                        part for part in (context_text, attached_file_context) if part
                    )
                context_label = (
                    "[Local memory, knowledge, and explicitly attached file context]"
                    if include_private_context or attached_file_context
                    else "[No local conversation history or retrieved documents are included]"
                )
                provider_privacy_instruction = (
                    "This is the explicitly selected online provider. Only include local context "
                    "if the user approved it for this session."
                    if provider_type == "online"
                    else f"This is the local {selected_local_runtime.name} provider."
                )
                code_task_instructions = (
                    f"""This is a code creation/modification task. Work only inside:
{active_code_workspace.root}
Create or update a relevant unit-test file in this project. Before each subtask checkpoint, run run_project_unit_tests and call checkpoint_code_task with the exact changed project-relative code and test paths. The checkpoint tool reruns tests and refuses commits if tests fail or no test file changed. At task end call finalize_code_task; if tests fail, diagnose and repair the failure before trying again. Do not run git commands manually. Never add a remote, push, or modify the original source project. Report the isolated path and checkpoint commit IDs."""
                    if active_code_workspace is not None
                    else ""
                )
                planning_mode_instruction = (
                    "This turn is planning-only. Before any SQLite planner write, "
                    "call read_table_schema for the destination table. Read the "
                    "reported column types and actual constraints, then tailor "
                    "plan content to those constraints; semantically summarize "
                    "only when a stated limit requires it. Do not use fixed "
                    "truncation or generic static summaries. Then use "
                    "create_task_plan to persist "
                    "a bounded, executable checklist in SQLite. Include "
                    "assumptions, constraints, proposed research questions, and "
                    "for each step dependencies, validation criteria, proof "
                    "points, risks, and relevant edge cases. When up-to-date external "
                    "facts are necessary, you may propose a focused web_search query. "
                    "Runtime checks connectivity and asks for explicit consent before "
                    "sending it; use only returned titles and URLs as citations. "
                    "Citations are saved by runtime as untrusted research references. "
                    "If research is declined/offline, mark the plan incomplete and "
                    "leave the questions unresolved. Do not modify files or run "
                    "commands. The plan remains inactive until the user approves it "
                    "with /tasks."
                    if planning_only
                    else ""
                )
                active_task_instruction = ""
                if include_private_context:
                    active_task_id = _rt.get_tool_context().task_id
                    active_task = await _rt._load_task(memory, active_task_id)
                    if (
                        active_task
                        and active_task["status"] == "active"
                        and active_task["approved_revision"] == active_task["revision"]
                        and active_task["approved_digest"] == active_task["digest"]
                    ):

                        def _plan_field(step: dict, name: str) -> str:
                            value = step.get(name)
                            if isinstance(value, (list, tuple)):
                                return ", ".join(str(item) for item in value)
                            return str(value or "")

                        active_task_instruction = (
                            "Current user-approved SQLite task plan (reference, "
                            "not authorization beyond its recorded scope): "
                            f"task_id={active_task['task_id']}; "
                            f"revision={active_task['revision']}; "
                            f"type={active_task['task_type']}; "
                            f"goal={active_task['goal']}; "
                            f"assumptions={'; '.join(active_task.get('assumptions') or [])}; "
                            f"constraints={'; '.join(active_task.get('constraints') or [])}; "
                            "steps="
                            + "; ".join(
                                " ".join(
                                    part
                                    for part in (
                                        f"{step['step_id']} [{step['status']}] {_plan_field(step, 'description')}",
                                        (
                                            "deps=" + _plan_field(step, "dependencies")
                                            if step.get("dependencies")
                                            else ""
                                        ),
                                        (
                                            "validation="
                                            + _plan_field(step, "validation")
                                            if step.get("validation")
                                            else ""
                                        ),
                                        (
                                            "proof=" + _plan_field(step, "proof")
                                            if step.get("proof")
                                            else ""
                                        ),
                                        (
                                            "risks=" + _plan_field(step, "risks")
                                            if step.get("risks")
                                            else ""
                                        ),
                                        (
                                            "edge_cases="
                                            + _plan_field(step, "edge_cases")
                                            if step.get("edge_cases")
                                            else ""
                                        ),
                                    )
                                    if part
                                )
                                for step in active_task["steps"]
                            )
                            + ". Persist truthful progress using update_todo_step "
                            "at step boundaries. Model-reported completion is not "
                            "verification; the user/runtime must verify evidence. "
                            "If blocked by a failed tool, unavailable source, or "
                            "invalid assumption, explain what failed, state what "
                            "remains unverified, and ask whether the user wants to "
                            "revise the plan or try a different strategy; never "
                            "silently change approved scope."
                        )
                tool_limits_instruction = (
                    f"At most {tool_iteration_limit} tool rounds and "
                    f"{tool_call_limit} tool calls. "
                    if tool_iteration_limit is not None and tool_call_limit is not None
                    else "Tool rounds and total tool-call count are uncapped. "
                )
                _project_instructions = await _rt.asyncio.to_thread(_rt.project_instructions)
                _project_instructions_block = (
                    f"\nProject instructions (from {_rt.PROJECT_INSTRUCTIONS_FILE}):\n"
                    f"{_project_instructions}\n"
                    if _project_instructions
                    else ""
                )
                system_prompts = _rt.build_system_messages(
                    base_prompt=_rt.SYSTEM_PROMPT,
                    tool_limits_instruction=tool_limits_instruction,
                    deadline_seconds=_rt.MAX_TASK_SECONDS,
                    max_tool_output_chars=_rt.MAX_TOOL_OUTPUT_CHARS,
                    privacy_instruction=provider_privacy_instruction,
                    permission_mode=turn_permission_mode,
                    datetime_context=_rt._current_datetime_context(),
                    planning_mode_instruction=planning_mode_instruction,
                    active_task_instruction=active_task_instruction,
                    code_task_instructions=code_task_instructions,
                    project_instructions_block=_project_instructions_block,
                )
                if active_skill:
                    system_prompts.append(
                        _rt.SystemMessage(content=active_skill.system_prompt)
                    )
                prompt_budget, output_budget = _rt.calculate_prompt_budgets(
                    system_prompts + [_rt.SystemMessage(content=context_summary)],
                    effective_context,
                    _output_ceiling,
                )
                _needs_compact = _rt.needs_history_compaction(
                    chat_history,
                    _rt.messages_tokens([_rt.HumanMessage(content=user_input)]),
                    prompt_budget,
                    _rt.CONTEXT_COMPACTION_THRESHOLD,
                    _rt.MAX_HISTORY_MESSAGES,
                )
                if _rt.context_engine_is_enabled():
                    with _rt.contextlib.suppress(Exception):
                        chat_history, _needs_compact = _rt.plan_turn_compaction(
                            _rt.ContextEngine.from_config(),
                            chat_history,
                            _rt.messages_tokens([_rt.HumanMessage(content=user_input)]),
                            prompt_budget,
                            _rt.CONTEXT_COMPACTION_THRESHOLD,
                            _rt.MAX_HISTORY_MESSAGES,
                            keep_recent=_rt.CONTEXT_KEEP_RECENT_MESSAGES,
                        )
                if _needs_compact:
                    try:
                        chat_history, context_summary = await _rt.compact_history(
                            llm,
                            chat_history,
                            context_summary,
                            keep_recent=_rt.CONTEXT_KEEP_RECENT_MESSAGES,
                            max_chars=_rt.CONTEXT_SUMMARY_CHARS,
                            source_token_limit=max(200, prompt_budget // 2),
                            notify=lambda text, sui=session_ui: sui.print(
                                f"[info][Context][/info] {text}"
                            ),
                            model_name=selected_model,
                        )
                    except (ValueError, RuntimeError, OSError) as exc:
                        _rt.console.print(
                            f"[warning][Context] Compaction failed ({type(exc).__name__}); trimming recent history.[/warning]"
                        )
                        chat_history = chat_history[-_rt.MAX_HISTORY_MESSAGES:]
                summary_message = _rt.summary_system_message(context_summary)
                if summary_message is not None:
                    system_prompts.append(summary_message)
                    prompt_budget, output_budget = _rt.calculate_prompt_budgets(
                        system_prompts,
                        effective_context,
                        _output_ceiling,
                    )
                if prompt_budget < 1:
                    _rt.console.print(
                        "[error]The system instructions exceed this model's configured "
                        "context window. Reduce the active skill/system prompt or "
                        "increase agent.max_context_tokens.[/error]"
                    )
                    continue
                _turn_prompt = _rt.build_turn_prompt(
                    _context_engine,
                    _context_allocation,
                    context_label=context_label,
                    system_prompts=system_prompts,
                    tools_list=tools_list,
                    active_skill=active_skill,
                    active_task_instruction=active_task_instruction,
                    attached_file_context=attached_file_context,
                    context_summary=context_summary,
                    episodic_context=episodic_context,
                    context_text=context_text,
                    user_input=user_input,
                    chat_history=chat_history,
                    prompt_budget=prompt_budget,
                )
                if _turn_prompt.system_text is not None:
                    system_prompts = [_rt.SystemMessage(content=_turn_prompt.system_text)]
                enriched_input = _turn_prompt.enriched_input
                prompt_history = _turn_prompt.prompt_history
                context_stats = _rt.estimate_context_window(
                    prompt_history,
                    enriched_input,
                    max_context=effective_context - output_budget,
                    system_prompts=system_prompts,
                )
                usage = _rt._print_context_state(
                    context_stats, output_budget, selected_model, turn_permission_mode
                )
                # Store a structured context report for inspection (Phase 6).
                _report = _rt.build_runtime_context_report(
                    effective_context,
                    prompt_history,
                    system_prompts,
                    enriched_input,
                    user_input,
                    allocation=_context_allocation,
                )
                messages, _context_meta = _rt.prepare_context_request(
                    system_prompts=system_prompts,
                    prompt_history=prompt_history[-_rt.MAX_HISTORY_MESSAGES:],
                    user_message=_rt.HumanMessage(content=enriched_input),
                    policy=_rt._CONTEXT_CACHE_STATE["policy"],
                    provider=provider_type,
                    previous_hash=_rt._CONTEXT_CACHE_STATE["prefix_hash"],
                )
                if _report is not None:
                    _report.update(_context_meta)
                    _rt._CONTEXT_REPORT_STATE["value"] = _report
                    _rt.log_context_allocation(_report, _context_meta.get("cache"))
                _rt._CONTEXT_CACHE_STATE["prefix_hash"] = _context_meta["cache"][
                    "prefix_hash"
                ]
                turn_id = _rt.uuid.uuid4().hex
                _f_state = _rt.f_integration.begin_turn(
                    turn_id, user_input, effective_context, non_interactive
                )
                _tool_context = _rt.get_tool_context()
                _tool_context.turn_id = turn_id
                _rt.set_tool_context(_tool_context)
                # The reader starts with the turn, so the pane keeps accepting
                # steering input through the first model call; the prompt path
                # stops a reader left alive by a pre-turn failure.
                _turn_control, _steering_channel = _rt.begin_steering_turn(
                    interactive=interactive, session_ui=session_ui
                )
                start_time = _rt.time.monotonic()
                chat_transcript = _rt.ChatTranscript(console=_rt.console, sink=chat_screen)
                chat_transcript.add_message("user", user_input, echo=False)
                deadline = start_time + _rt.MAX_TASK_SECONDS
                with _rt.f_integration.guard_turn_start(_f_state):
                    (
                        llm,
                        llm_with_tools,
                        selected_model,
                        capabilities,
                        response,
                        selected_local_runtime,
                    ) = await _rt._invoke_initial_model_with_fallback(
                        llm=llm,
                        llm_with_tools=llm_with_tools,
                        tools_list=tools_list,
                        messages=messages,
                        deadline=deadline,
                        selected_model=selected_model,
                        provider_type=provider_type,
                        selected_local_runtime=selected_local_runtime,
                        available_models=available_models,
                        capabilities=capabilities,
                        thinking_enabled=thinking_enabled,
                        thinking_effort=thinking_effort,
                        status_message=status_message,
                        usage=usage,
                        console=_rt.console,
                        memory=memory,
                        session_id=session_id,
                        interactive=interactive,
                        input_fn=(
                            _steering_channel.console_input
                            if _steering_channel
                            else _rt.console.input
                        ),
                        discover=_rt._discover_available_local_runtimes,
                        first_local_turn=not _local_model_has_answered,
                        cancel_event=_turn_control.cancel_event,
                    )
                    _local_model_has_answered = (
                        _local_model_has_answered or provider_type == "local"
                    )
                    if selected_local_runtime is not None:
                        available_models = list(
                            selected_local_runtime.models or available_models
                        )

                async def _run_agent_turn(
                    response,
                    session_ui=session_ui,
                    _f_state=_f_state,
                    _turn_control=_turn_control,
                    _steering_channel=_steering_channel,
                ) -> _rt.Any:  # noqa: B008 - defaults bind the per-turn controls
                    nonlocal tools_list, llm_with_tools
                    iteration = 0
                    tool_call_count = 0
                    while getattr(response, "tool_calls", None) and (
                        tool_iteration_limit is None or iteration < tool_iteration_limit  # noqa: B023
                    ):
                        iteration += 1
                        _iter_start = _rt.f_integration.record_iteration(
                            _f_state,  # noqa: B023
                            iteration,
                        )
                        if (
                            iteration == 1
                            and response.content
                            and not isinstance(response, _rt.AIMessageChunk)
                        ):
                            plan_text = str(response.content).strip()
                            if plan_text:
                                session_ui.print_markup(_rt.plan_line(plan_text))
                        iteration_label = (
                            f"{iteration} of {tool_iteration_limit}"  # noqa: B023
                            if tool_iteration_limit is not None  # noqa: B023
                            else str(iteration)
                        )
                        session_ui.print_markup(
                            f"[info][Agent Loop] Plan/act/verify step "
                            f"{iteration_label}...[/info]"
                        )
                        for tool_call in response.tool_calls:
                            _rt._display_tool_request(tool_call)
                        messages.append(response)  # noqa: B023
                        tool_tasks = []
                        blocked_tool_messages = []
                        declined_media_calls = []
                        authorized_planning_searches = {}
                        state = _rt._PreflightState(
                            tool_tasks=[],
                            blocked_tool_messages=[],
                            declined_media_calls=[],
                            planning_tool_seen=False,
                            authorized_planning_searches={},
                            task_action_seen=False,
                            tool_call_count=tool_call_count,
                        )
                        # Permission, consent, and approval prompts read stdin;
                        # the steering reader must not compete with them.
                        if _steering_channel:
                            _steering_channel.pause()
                        await _rt._preflight_tool_calls(
                            response=response,
                            state=state,
                            network_consent_state=network_consent_state,
                            provider_type=provider_type,  # noqa: B023
                            capabilities=capabilities,  # noqa: B023
                            planning_only=planning_only,  # noqa: B023
                            turn_permission_mode=turn_permission_mode,  # noqa: B023
                            tool_call_limit=tool_call_limit,  # noqa: B023
                            start_time=start_time,  # noqa: B023
                            deadline=deadline,  # noqa: B023
                            memory=memory,
                            planning_research_citations=planning_research_citations,  # noqa: B023
                            console=_rt.console,
                        )
                        tool_tasks = state.tool_tasks
                        blocked_tool_messages = state.blocked_tool_messages
                        declined_media_calls = state.declined_media_calls
                        authorized_planning_searches = (
                            state.authorized_planning_searches
                        )
                        tool_call_count = state.tool_call_count
                        response, stop = await _rt._execute_tool_batch(
                            response=response,
                            session_id=session_id,
                            tool_tasks=tool_tasks,
                            blocked_tool_messages=blocked_tool_messages,
                            declined_media_calls=declined_media_calls,
                            authorized_planning_searches=authorized_planning_searches,
                            planning_research_citations=planning_research_citations,  # noqa: B023
                            messages=messages,  # noqa: B023
                            provider_type=provider_type,  # noqa: B023
                            planning_only=planning_only,  # noqa: B023
                            deadline=deadline,  # noqa: B023
                            console=_rt.console,
                        )
                        if _steering_channel:
                            _steering_channel.resume()
                        _rt.f_integration.finish_iteration(
                            _f_state,  # noqa: B023
                            iteration,
                            _iter_start,
                            "ok",
                        )
                        if getattr(state, "capability_approved", False):
                            tools_list, llm_with_tools = _rt.f_integration.rebuild_tools(
                                base_tools_list,  # noqa: B023
                                user_input,  # noqa: B023
                                llm,  # noqa: B023
                            )
                        if stop or _turn_control.stop_requested:
                            break
                        for steer in _turn_control.drain():
                            messages.append(  # noqa: B023
                                _rt.HumanMessage(content=steer.prompt_text)
                            )
                        await _rt.compact_loop_messages(
                            llm,  # noqa: B023
                            messages,  # noqa: B023
                            context_stats["max"],  # noqa: B023
                            threshold=_rt.CONTEXT_COMPACTION_THRESHOLD,
                            max_chars=_rt.CONTEXT_SUMMARY_CHARS,
                            notify=lambda text, sui=session_ui: sui.print(
                                f"[info][Context][/info] {text}"
                            ),
                            model_name=selected_model,  # noqa: B023
                        )
                        usage = (_rt.messages_tokens(messages), context_stats["max"])  # noqa: B023
                        _plan_summary = _rt.f_integration.get_plan_summary(_f_state)  # noqa: B023
                        # Only inject real (non-synthetic) plans into the model context.
                        if _plan_summary and not _rt.f_integration.is_synthetic_plan(
                            _f_state
                        ):  # noqa: B023
                            messages.append(  # noqa: B023
                                _rt.SystemMessage(content=f"[Task plan]\n{_plan_summary}")
                            )
                        try:
                            response = await _rt._invoke_with_status(
                                llm_with_tools,  # noqa: B023
                                messages,  # noqa: B023
                                deadline,  # noqa: B023
                                model_name=selected_model,  # noqa: B023
                                status_message="Processing tool outputs...",
                                local_model=provider_type == "local",  # noqa: B023
                                first_local_turn=False,  # noqa: B023
                                thinking_enabled=thinking_enabled,  # noqa: B023
                                context_usage=usage,
                                cancel_event=_turn_control.cancel_event,
                            )
                        except Exception as exc:  # noqa: BLE001 - wraps any model error after tool execution; re-raised as RuntimeError
                            if provider_type == "online":  # noqa: B023
                                raise RuntimeError(
                                    "Online model failed after tool execution. "
                                    + _rt._online_request_failure(exc)
                                ) from None
                            raise RuntimeError(
                                f"Model failed after tool execution: {exc}"
                            ) from exc
                    if getattr(response, "tool_calls", None):
                        messages.append(response)  # noqa: B023
                        limit_message = (
                            "Error: The configured tool-call limit was reached. "
                            "The requested task is not verified complete."
                            if enforce_tool_call_limits  # noqa: B023
                            else (
                                "Error: The request time budget was reached. "
                                "The requested task is not verified complete."
                            )
                        )
                        messages.extend(  # noqa: B023
                            _rt.ToolMessage(
                                content=limit_message,
                                tool_call_id=call.get("id"),
                            )
                            for call in response.tool_calls
                        )
                        if deadline <= _rt.time.monotonic():  # noqa: B023
                            response = _rt.AIMessage(
                                content="The task execution budget was exhausted. "
                                "Some work may be complete, but the requested outcome "
                                "was not verified."
                            )
                        else:
                            response = await _rt._invoke_with_status(
                                llm,  # noqa: B023
                                messages  # noqa: B023
                                + [
                                    _rt.SystemMessage(
                                        content="Stop requesting tools. Report what was completed, "
                                        "what remains unverified, and that the execution budget ended."
                                    )
                                ],
                                deadline,  # noqa: B023
                                model_name=selected_model,  # noqa: B023
                                status_message="Finalizing response...",
                                local_model=provider_type == "local",  # noqa: B023
                                first_local_turn=False,  # noqa: B023
                                thinking_enabled=thinking_enabled,  # noqa: B023
                                cancel_event=_turn_control.cancel_event,
                            )
                    if (
                        not getattr(response, "tool_calls", None)
                        and not _rt.message_text(response).strip()
                        and any(isinstance(m, _rt.ToolMessage) for m in messages)  # noqa: B023
                        and deadline > _rt.time.monotonic()  # noqa: B023
                    ):
                        session_ui.print_markup(
                            "[info][Context][/info] The model gave no answer after the tool "
                            "results; asking it once to answer from them..."
                        )
                        response = await _rt._invoke_with_status(
                            llm,  # noqa: B023
                            messages  # noqa: B023
                            + [
                                _rt.SystemMessage(
                                    content="Answer the user's request now in plain text, "
                                    "using the tool results above."
                                )
                            ],
                            deadline,  # noqa: B023
                            model_name=selected_model,  # noqa: B023
                            status_message="Finalizing response...",
                            local_model=provider_type == "local",  # noqa: B023
                            first_local_turn=False,  # noqa: B023
                            thinking_enabled=thinking_enabled,  # noqa: B023
                            cancel_event=_turn_control.cancel_event,
                        )
                    return response

                session_ui.bind(
                    model=selected_model,
                    permission=turn_permission_mode,
                    output_tokens=output_budget,
                )
                session_ui.set_context(*usage)
                session_ui.turn_started(user_input)
                with _rt.contextlib.suppress(Exception):  # noqa: BLE001 - optional best-effort context feature
                    _rt.reset_internet_check_cache()
                with _rt.contextlib.suppress(Exception):  # noqa: BLE001 - optional best-effort context feature
                    _rt.reset_internet_check_for_turn()
                try:
                    response = await _run_agent_turn(response)
                finally:
                    if _steering_channel:
                        _steering_channel.stop()
                    _pending_user_input = _turn_control.finish_turn()
                    _rt.f_integration.finish_turn(_f_state)
                    session_ui.set_generation(
                        getattr(response, "generation_stats", None)
                    )
                    session_ui.set_processing(False)
                if _rt.SHOW_TURN_STATS:
                    session_ui.turn_finished()
                else:
                    session_ui._footer.turn_finished()
                full_output_content = await _rt._store_turn_output(
                    response=response,
                    session_ui=session_ui,
                    chat_transcript=chat_transcript,
                    retrieved_citations=retrieved_citations,
                    active_code_workspace=active_code_workspace,
                    cleanup_code_task=cleanup_code_task,
                    memory=memory,
                    session_id=session_id,
                    user_input=user_input,
                    turn_id=turn_id,
                    chat_history=chat_history,
                    chat_screen=chat_screen,
                )
                if non_interactive:
                    _LAST_HEADLESS_RESPONSE = full_output_content
                session_summary_saved = False
                _rt._SESSION_STATS.turns += 1
                chat_history = chat_history[-_rt.MAX_HISTORY_MESSAGES:]
        except KeyboardInterrupt, _rt.asyncio.CancelledError:
            cleanup_code_task(finalize=False)
            _rt._acknowledge_interrupt()
            if non_interactive:
                return
            _rt.console.print(
                "[warning]Turn interrupted; session kept. Press Ctrl+C twice to exit.[/warning]"
            )
            continue
        except RuntimeError as rte:
            cleanup_code_task(finalize=False)
            _rt.log_event(
                _rt.RUN_LOGGER,
                "agent.turn.failed",
                level=_rt.logging.ERROR,
                session_id=session_id,
                turn_index=_rt._SESSION_STATS.turns + 1,
                error_type=type(rte).__name__,
                exc_info=True,
            )
            _rt.console.print(f"\n[error][Exception] {rte!s}[/error]")
            _rt.console.print(
                "[error][Action Required] Review the error and local model/tool configuration.[/error]\n"
            )
            continue
        except (ValueError, OSError) as ex:
            cleanup_code_task(finalize=False)
            _rt.log_event(
                _rt.RUN_LOGGER,
                "agent.turn.unexpected_failure",
                level=_rt.logging.ERROR,
                session_id=session_id,
                turn_index=_rt._SESSION_STATS.turns + 1,
                error_type=type(ex).__name__,
                exc_info=True,
            )
            _rt.console.print(
                f"\n[error][Exception] Unexpected runtime error: {ex!s}[/error]\n"
            )
            continue
        if model_selection_failed:
            continue
        if _mission_next := _rt._mission_runtime.after_turn(full_output_content, response):
            _pending_user_input = _mission_next
        if _pending_user_input is None:
            break


async def run_agent_cli_async(
    *,
    verbose_startup: bool = False,
    resume_session: str | None = None,
    continue_session: bool = False,
    prompt: str | None = None,
    output: str = "text",
    permission_mode: str | None = None,
    non_interactive: bool = False,
    interactive: bool = True,
    input_provider=None,
):
    """Own runtime resources and restore dynamically registered global tools."""
    from . import runtime as _rt

    import signal as _signal

    def _sync_sigint_handler(_signum, _frame):
        raise KeyboardInterrupt

    with _rt.contextlib.suppress(ValueError, OSError):
        _signal.signal(_signal.SIGINT, _sync_sigint_handler)
    original_mcp_tools = set(_rt.MCP_TOOL_NAMES)
    original_workspace_root = _rt.SandboxManager.get_root_or_none()
    try:
        while True:
            outcome = await _rt._run_agent_cli_session(
                verbose_startup=verbose_startup,
                resume_session=resume_session,
                continue_session=continue_session,
                prompt=prompt,
                output=output,
                permission_mode=permission_mode,
                non_interactive=non_interactive,
                interactive=interactive,
                input_provider=input_provider,
            )
            if outcome != "reconfigure":
                break
    finally:
        # Close any session surface an exit point, an exception or an abort
        # left open. Explicit closes have already run, so this is a no-op then.
        from ui.session_ui import close_active_sessions

        close_active_sessions()
        # Leave the full-screen surface before shutdown messages so cleanup
        # warnings and the final status print land in normal scrollback.
        from ui.chat_screen import active_chat_screen

        _screen = active_chat_screen()
        if _screen is not None:
            _screen.stop()
        # Erase any live status ribbon before shutdown messages and the final
        # Goodbye print, so the footer cannot outlive the session.
        from ui.status_bar import get_active_footer

        _footer = get_active_footer(_rt.console)
        if _footer is not None:
            _footer.stop()
        if _rt._ACTIVE_RAG_TASK is not None and not _rt._ACTIVE_RAG_TASK.done():
            _rt._ACTIVE_RAG_TASK.cancel()
            await _rt.asyncio.gather(_rt._ACTIVE_RAG_TASK, return_exceptions=True)
        _ACTIVE_RAG_TASK = None
        if _rt._TASK_LEASE_HEARTBEAT is not None:
            _rt._TASK_LEASE_HEARTBEAT.cancel()
            await _rt.asyncio.gather(_rt._TASK_LEASE_HEARTBEAT, return_exceptions=True)
            _TASK_LEASE_HEARTBEAT = None
        if _rt._ACTIVE_MEMORY is not None:
            try:
                active_task_id = _rt.get_tool_context().task_id
                if active_task_id:
                    try:
                        task = _rt._ACTIVE_MEMORY.get_task(active_task_id)
                        if task and task["status"] == "active":
                            _rt._ACTIVE_MEMORY.set_task_status(
                                active_task_id,
                                "interrupted",
                                owner_id=_rt.get_tool_context().runtime_owner_id,
                            )
                    except (ValueError, _rt.sqlite3.Error, OSError) as exc:
                        _rt.console.print(
                            "[warning][Shutdown warning] Could not persist the "
                            f"task interruption: {exc}[/warning]"
                        )
            except Exception as exc:  # noqa: BLE001 - shutdown must not raise while preparing close
                _rt.log_event(
                    _rt.RUN_LOGGER,
                    "memory.shutdown_failed",
                    level=_rt.logging.ERROR,
                    error_type=type(exc).__name__,
                    exc_info=True,
                )
                _rt.console.print(
                    f"[warning][Shutdown warning] Could not prepare SQLite memory close: {exc}[/warning]"
                )
        await _rt._discard_session_startup()
        for tool_name in set(_rt.MCP_TOOL_NAMES) - original_mcp_tools:
            _rt.AVAILABLE_TOOLS.pop(tool_name, None)
            _rt.MCP_TOOL_NAMES.discard(tool_name)
            _rt.MCP_TOOL_SOURCES.pop(tool_name, None)
            _rt.MCP_TOOL_TRANSPORTS.pop(tool_name, None)
        for tool_name in (
            "run_project_unit_tests",
            "checkpoint_code_task",
            "finalize_code_task",
        ):
            _rt.AVAILABLE_TOOLS.pop(tool_name, None)
        _tool_context = _rt.get_tool_context()
        _tool_context.skill_session_id = None
        _tool_context.task_session_id = None
        _tool_context.task_id = None
        _tool_context.code_task = None
        _rt.set_tool_context(_tool_context)
        if original_workspace_root is not None:
            _rt.SandboxManager.set_root(str(original_workspace_root))
        await _rt.close_outbound_http_clients()
        _rt.close_mcp_sandbox_dirs()
        _rt.clear_captured_images()


def run_agent_cli(
    *,
    verbose_startup: bool = False,
    resume_session: str | None = None,
    continue_session: bool = False,
    prompt: str | None = None,
    output: str = "text",
    permission_mode: str | None = None,
    non_interactive: bool = False,
    interactive: bool = True,
    input_provider=None,
):
    from . import runtime as _rt

    _rt.asyncio.run(
        _rt.run_agent_cli_async(
            verbose_startup=verbose_startup,
            resume_session=resume_session,
            continue_session=continue_session,
            prompt=prompt,
            output=output,
            permission_mode=permission_mode,
            non_interactive=non_interactive,
            interactive=interactive,
            input_provider=input_provider,
        )
    )


_LAZY_TOOL_NAMES = {
    "AVAILABLE_TOOLS",
    "LOCAL_MEDIA_TOOL_NAMES",
    "LOCAL_ONLY_NETWORK_TOOL_NAMES",
    "MCP_TOOL_NAMES",
    "MCP_TOOL_SOURCES",
    "MCP_TOOL_TRANSPORTS",
    "NETWORK_TOOL_NAMES",
    "approved_tool_invocation",
    "clear_schema_reads",
    "close_mcp_sandbox_dirs",
    "close_outbound_http_clients",
    "describe_tool_catalog",
    "get_tool_context",
    "has_internet_connection",
    "load_configured_mcp_tools",
    "ollama_client_kwargs",
    "set_tool_context",
    "approve_local_capture",
}
_LAZY_MEDIA_NAMES = {"approve_local_capture", "clear_captured_images"}
_LAZY_INTERACTIVE_NAMES = {
    "_format_interactive_help",
    "include_file_context",
    "include_folder_context",
    "load_custom_slash_commands",
    "prompt_user_input",
}
_LAZY_COMMAND_DISPATCH_NAMES = {
    "handle_session_command",
    "handle_scroll_command",
    "dispatch_session_command",
    "dispatch_scroll_command",
}
_LAZY_MODEL_SELECTION_NAMES = {
    "_discover_available_local_runtimes",
    "_effective_context_window",
    "_make_selected_local_chat_model",
    "inspect_openai_compatible_model_capabilities",
    "request_limits_for_model",
    "request_limits_for_provider",
    "select_online_model",
}
_LAZY_TASK_COMMAND_NAMES = {"_run_task_management"}
_LAZY_TOOL_DISPLAY_NAMES = {
    "_append_captured_images_from_tool_results",
    "_display_tool_error",
    "_display_tool_request",
    "_display_tool_result",
    "_local_image_input_error",
    "_redact_sensitive_values",
    "_redact_tool_arguments",
    "_tool_log_redactions",
    "_tool_result_is_error",
}
