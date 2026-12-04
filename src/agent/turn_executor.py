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
    from .session.session_prepare import prepare_session

    prepared = await prepare_session(
        verbose_startup=verbose_startup,
        resume_session=resume_session,
        continue_session=continue_session,
        non_interactive=non_interactive,
        interactive=interactive,
        input_provider=input_provider,
        permission_mode=permission_mode,
    )
    if prepared is None:
        return
    (
        setup,
        memory,
        local_runtimes,
        isolation_warning,
        vectorstore,
        docs_input,
        is_rag_active,
        rag_signature,
        rag_last_check,
        rag_task,
        skills_folder_input,
        loaded_skills,
        custom_slash_commands,
        mode_label,
        session_id,
        network_consent_state,
        thinking_enabled,
        thinking_effort,
        permission_mode,
    ) = prepared
    from .session.session_provider_selection import select_provider as _select_provider_phase
    from .session.session_run_turns import run_turns as _run_turns_phase

    provider_preference = _rt.ProviderPreference()
    while True:
        selected = await _select_provider_phase(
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
            rag_signature=rag_signature,
            rag_last_check=rag_last_check,
            rag_task=rag_task,
            session_id=session_id,
            skills_folder_input=skills_folder_input,
            docs_input=docs_input,
            non_interactive=non_interactive,
            interactive=interactive,
            input_provider=input_provider,
            setup=setup,
        )
        if selected is None:
            if provider_preference.exit_requested:
                return
            if non_interactive:
                _rt.get_event_bus().subscribe(_rt.Event, _rt.json_output.emit_event)
                return
            continue
        if isinstance(selected, str):
            return "reconfigure"
        _turns_result = await _run_turns_phase(
            selected=selected,
            memory=memory,
            session_id=session_id,
            non_interactive=non_interactive,
            interactive=interactive,
            permission_mode=permission_mode,
            thinking_enabled=thinking_enabled,
            thinking_effort=thinking_effort,
            skills_folder_input=skills_folder_input,
            docs_input=docs_input,
            isolation_warning=isolation_warning,
            loaded_skills=loaded_skills,
            custom_slash_commands=custom_slash_commands,
            network_consent_state=network_consent_state,
            setup=setup,
            vectorstore=vectorstore,
            is_rag_active=is_rag_active,
            rag_signature=rag_signature,
            rag_last_check=rag_last_check,
            rag_task=rag_task,
            provider_preference=provider_preference,
            prompt=prompt,
            output=output,
        )
        prompt = None
        if _turns_result == "exit":
            return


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
