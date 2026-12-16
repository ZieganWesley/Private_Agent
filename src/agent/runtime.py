# ruff: noqa: F401, I001, E402
# F401 stays: this module re-exports names for the package facade.
from __future__ import annotations
import asyncio
import contextlib
import hashlib
import importlib.util
import json
import logging
import os
import pathlib
import re
import sqlite3
import sys
import time
import uuid
from dataclasses import dataclass
from typing import Any, TYPE_CHECKING
from .lazy_imports import _LazyModule, _LazyProxy

if TYPE_CHECKING:
    from langchain_core.messages import (
        AIMessage,
        AIMessageChunk,
        HumanMessage,
        SystemMessage,
        ToolMessage,
    )
else:
    AIMessage = _LazyProxy("langchain_core.messages", "AIMessage")
    AIMessageChunk = _LazyProxy("langchain_core.messages", "AIMessageChunk")
    HumanMessage = _LazyProxy("langchain_core.messages", "HumanMessage")
    SystemMessage = _LazyProxy("langchain_core.messages", "SystemMessage")
    ToolMessage = _LazyProxy("langchain_core.messages", "ToolMessage")
InMemoryHistory = _LazyProxy("prompt_toolkit.history", "InMemoryHistory")
Table = _LazyProxy("rich.table", "Table")
capability_packs = _LazyModule("agent.capabilities")
f_integration = _LazyModule("agent.runtime_f_integration")

from config import (
    AGENT_PERMISSION_MODE,
    APP_CONFIG,
    APPROVED_EXTRA_FOLDERS,
    SANDBOX_NETWORK_DEFAULT,
    CODE_OUTPUT_ROOT,
    CONFIG_FILE_PATH,
    CONTEXT_COMPACTION_THRESHOLD,
    CONTEXT_KEEP_RECENT_MESSAGES,
    CONTEXT_SUMMARY_CHARS,
    CONVERSATION_RETENTION_DAYS,
    DEFAULT_DB_PATH,
    ENABLE_WEB_RESEARCH,
    EPISODE_RETENTION_DAYS,
    MAX_CONTEXT_TOKENS,
    MAX_HISTORY_MESSAGES,
    MAX_OUTPUT_TOKENS,
    MAX_TASK_SECONDS,
    MAX_TOOL_CALLS,
    MAX_TOOL_ITERATIONS,
    MAX_TOOL_OUTPUT_CHARS,
    MCP_AUTO_APPROVE_TOOLS,
    MCP_SERVERS,
    ONLINE_PERMISSION_OVERRIDE,
    OVERRIDE_TOOL_LIST,
    PERMISSION_ALLOW_RULES,
    PERMISSION_DENY_RULES,
    PREFERRED_MODEL,
    PROJECT_INSTRUCTIONS_FILE,
    RAG_AUTO_REFRESH_SECONDS,
    RAG_DOCS_DEFAULT,
    RAG_DOCUMENTS_ONLY,
    RAG_INDEX_PATH,
    REGISTERED_SKILL_RETENTION_DAYS,
    SKILLS_FOLDER_DEFAULT,
    GROUPED_HELP,
    SHOW_TURN_DIVIDER,
    SHOW_TURN_STATS,
    SHOW_WELCOME_SCREEN,
    SYSTEM_PROMPT,
    TASK_STALE_AFTER_DAYS,
    THINKING_EFFORT_DEFAULT,
    THINKING_TOGGLE_DEFAULT,
    WEB_RESEARCH_CONSENT,
    WORKSPACE_ROOT_DEFAULT,
    load_or_create_config,
    merge_project_config,
)
from .lazy_imports import _LazyProxy

if TYPE_CHECKING:
    from database import PersistentMemory
    from .session.session_types import SessionSetup
else:
    PersistentMemory = _LazyProxy("database", "PersistentMemory")
    SessionSetup = _LazyProxy("agent.session.session_types", "SessionSetup")

Event = _LazyProxy("core.events", "Event")
ToolFinished = _LazyProxy("core.events", "ToolFinished")
ToolStarted = _LazyProxy("core.events", "ToolStarted")
get_event_bus = _LazyProxy("core.events", "get_event_bus")
collect_post_tool_hook_output = _LazyProxy(
    "core.hooks", "collect_post_tool_hook_output"
)
evaluate_pre_tool_hooks = _LazyProxy("core.hooks", "evaluate_pre_tool_hooks")
load_hooks = _LazyProxy("core.hooks", "load_hooks")
safe_run_session_start_hooks = _LazyProxy("core.hooks", "safe_run_session_start_hooks")
format_retrieved_citations = _LazyProxy("rag.citations", "format_retrieved_citations")
RUN_LOGGER = _LazyProxy("utils.run_logging", "RUN_LOGGER")
log_event = _LazyProxy("utils.run_logging", "log_event")
logging_context = _LazyProxy("utils.run_logging", "logging_context")
SandboxManager = _LazyProxy("sandbox", "SandboxManager")
compact_history = _LazyProxy("agent.compaction", "compact_history")
compact_loop_messages = _LazyProxy("agent.compaction", "compact_loop_messages")
message_text = _LazyProxy("agent.compaction", "message_text")
messages_tokens = _LazyProxy("agent.compaction", "messages_tokens")
needs_history_compaction = _LazyProxy("agent.compaction", "needs_history_compaction")
summary_system_message = _LazyProxy("agent.compaction", "summary_system_message")
ContextEngine = _LazyProxy("agent.context.context_engine", "ContextEngine")
context_engine_is_enabled = _LazyProxy("agent.context.context_engine", "is_enabled")
build_turn_prompt = _LazyProxy("agent.context.context_turn", "build_turn_prompt")
rag_budget_for = _LazyProxy("agent.context.context_turn", "rag_budget_for")
start_turn_context = _LazyProxy("agent.context.context_turn", "start_turn_context")
context_cache_policy = _LazyProxy(
    "agent.context.context_runtime", "context_cache_policy"
)
prepare_context_request = _LazyProxy(
    "agent.context.context_runtime", "prepare_context_request"
)
build_runtime_context_report = _LazyProxy(
    "agent.context.context_telemetry", "build_runtime_context_report"
)
log_context_allocation = _LazyProxy(
    "agent.context.context_telemetry", "log_context_allocation"
)
plan_turn_compaction = _LazyProxy(
    "agent.context.context_engine", "plan_turn_compaction"
)
from .console import console

_mission_runtime = _LazyModule("agent.commands.mission_runtime")
_mission_slash_command = _LazyProxy(
    "agent.commands.mission_runtime", "mission_slash_command"
)
_confirm_provider_selection = _LazyProxy(
    "agent.session.session_orchestration", "confirm_provider_selection"
)
_finalize_selected_rag = _LazyProxy(
    "agent.session.session_orchestration", "finalize_selected_rag"
)
_initialize_confirmed_rag = _LazyProxy(
    "agent.session.session_orchestration", "initialize_confirmed_rag"
)
_start_chat_surface = _LazyProxy(
    "agent.session.session_orchestration", "start_chat_surface"
)
begin_steering_turn = _LazyProxy("agent.steering_session", "begin_steering_turn")
from .lazy_imports import _LazyProxy

_build_learned_context = _LazyProxy("agent.memory_context", "_build_learned_context")
_build_relevant_episode_context = _LazyProxy(
    "agent.memory_context", "_build_relevant_episode_context"
)
_is_coding_guidance_request = _LazyProxy(
    "agent.memory_context", "_is_coding_guidance_request"
)
_load_task = _LazyProxy("agent.memory_context", "_load_task")
_prune_memory_retention = _LazyProxy("agent.memory_context", "_prune_memory_retention")
_retrieve_rag_documents = _LazyProxy("agent.memory_context", "_retrieve_rag_documents")
_save_turn_messages = _LazyProxy("agent.memory_context", "_save_turn_messages")
build_rag_context = _LazyProxy("agent.memory_context", "build_rag_context")
_authorize_network_research = _LazyProxy(
    "agent.permissions", "authorize_network_research"
)
_coding_allows_command_network = _LazyProxy(
    "agent.permissions", "coding_allows_command_network"
)
_coding_permission_mode = _LazyProxy("agent.permissions", "coding_permission_mode")
_coding_uses_isolated_copy = _LazyProxy(
    "agent.permissions", "coding_uses_isolated_copy"
)
_enforce_full_mode_impl = _LazyProxy(
    "agent.permissions", "enforce_full_mode_confirmation"
)
_evaluate_permission_rules = _LazyProxy(
    "agent.permissions", "evaluate_permission_rules"
)
_prompt_tool_approval = _LazyProxy("agent.permissions", "prompt_tool_approval")
_select_permission_mode_impl = _LazyProxy("agent.permissions", "select_permission_mode")
_tool_needs_permission = _LazyProxy("agent.permissions", "tool_needs_permission")
discover_project_resources = _LazyProxy(
    "agent.project_paths", "discover_project_resources"
)
build_system_messages = _LazyProxy("agent.prompt_prefix", "build_system_messages")
project_instructions = _LazyProxy("agent.prompt_prefix", "project_instructions")
calculate_prompt_budgets = _LazyProxy("agent.prompts", "calculate_prompt_budgets")
estimate_context_window = _LazyProxy("agent.prompts", "estimate_context_window")
_current_datetime_context = _LazyProxy("agent.prompts", "current_datetime_context")
_bind_tools = _LazyProxy("agent.providers.provider_fallback", "_bind_tools")
_invoke_initial_model_with_fallback = _LazyProxy(
    "agent.providers.provider_fallback", "_invoke_initial_model_with_fallback"
)
always_ask_provider = _LazyProxy(
    "agent.providers.provider_resume", "always_ask_provider"
)
auto_select_single_provider = _LazyProxy(
    "agent.providers.provider_resume", "auto_select_single_provider"
)
match_runtime_by_address = _LazyProxy(
    "agent.providers.provider_resume", "match_runtime_by_address"
)
persist_provider_choice = _LazyProxy(
    "agent.providers.provider_resume", "persist_provider_choice"
)
provider_record_for_resume = _LazyProxy(
    "agent.providers.provider_resume", "provider_record_for_resume"
)
_has_saved_online_config = _LazyProxy("agent.providers", "has_saved_online_config")
_online_request_failure = _LazyProxy("agent.providers", "online_request_failure")
resolve_session_id = _LazyProxy("agent.session.session_resume", "resolve_session_id")
take_over_session_task_lease = _LazyProxy(
    "agent.session.session_resume", "take_over_session_task_lease"
)
_SESSION_INFO = _LazyProxy("agent.session.session_state", "SESSION_INFO")
from .session.session_state import SESSION_STATS as _SESSION_STATS

_acknowledge_interrupt = _LazyProxy(
    "agent.session.session_summary", "_acknowledge_interrupt"
)
_history_with_summary = _LazyProxy(
    "agent.session.session_summary", "_history_with_summary"
)
_print_context_state = _LazyProxy(
    "agent.session.session_summary", "_print_context_state"
)
_print_session_statistics = _LazyProxy(
    "agent.session.session_summary", "_print_session_statistics"
)
_summarize_and_save_session = _LazyProxy(
    "agent.session.session_summary", "_summarize_and_save_session"
)
ProviderPreference = _LazyProxy("agent.session.session_types", "ProviderPreference")
ProviderSelection = _LazyProxy("agent.session.session_types", "ProviderSelection")
SessionRuntime = _LazyProxy("agent.session.session_types", "SessionRuntime")
_invoke_with_status = _LazyProxy("agent.streaming", "_invoke_with_status")
_visible_chunk_text = _LazyProxy("agent.streaming", "_visible_chunk_text")
_approved_coding_task_scope = _LazyProxy(
    "agent.task_commands", "_approved_coding_task_scope"
)
_planning_search_citations = _LazyProxy(
    "agent.task_commands", "_planning_search_citations"
)
TASK_LEASE_SECONDS = _LazyProxy("agent.task_lease", "TASK_LEASE_SECONDS")
_maintain_task_lease = _LazyProxy("agent.task_lease", "_maintain_task_lease")
undo_last_turn = _LazyProxy("agent.undo", "undo_last_turn")
command_dispatch = _LazyModule("agent.command_dispatch")  # noqa: F401
from .command_dispatch import _run_doctor_command  # noqa: F401

_provider_selection = _LazyModule("agent.provider_selection")  # noqa: F401
_choose_provider = _LazyProxy("agent.provider_selection", "_choose_provider")  # noqa: F401
_turn_executor = _LazyModule("agent.turn_executor")  # noqa: F401
_is_thinking_command_blocked = _LazyProxy(
    "agent.turn_executor", "_is_thinking_command_blocked"
)  # noqa: F401
_run_agent_cli_session = _LazyProxy("agent.turn_executor", "_run_agent_cli_session")  # noqa: F401
_store_turn_output = _LazyProxy("agent.turn_executor", "_store_turn_output")  # noqa: F401
_thinking_commands_disabled_for = _LazyProxy(
    "agent.turn_executor", "_thinking_commands_disabled_for"
)  # noqa: F401
run_agent_cli = _LazyProxy("agent.turn_executor", "run_agent_cli")  # noqa: F401
run_agent_cli_async = _LazyProxy("agent.turn_executor", "run_agent_cli_async")  # noqa: F401


def _device_tools_allowed(provider_type: str) -> bool:
    """Compatibility wrapper that honors runtime monkeypatches."""
    _provider_selection.ONLINE_PERMISSION_OVERRIDE = ONLINE_PERMISSION_OVERRIDE
    return _provider_selection._device_tools_allowed(provider_type)


def _tool_unavailable_reason(
    name: str,
    *,
    provider_type: str,
    capabilities: dict,
    isolation_warning: str | None,
) -> str | None:
    """Compatibility wrapper that honors runtime monkeypatches."""
    return _provider_selection._tool_unavailable_reason(
        name,
        provider_type=provider_type,
        capabilities=capabilities,
        isolation_warning=isolation_warning,
    )


def _tools_for_model(
    *,
    provider_type: str,
    capabilities: dict,
    isolation_warning: str | None,
) -> list:
    """Compatibility wrapper that honors runtime monkeypatches."""
    return _provider_selection._tools_for_model(
        provider_type=provider_type,
        capabilities=capabilities,
        isolation_warning=isolation_warning,
    )


_ALWAYS_ALLOWED_TOOLS: set[str] = set()
_ACTIVE_MEMORY: PersistentMemory | None = None
_ACTIVE_RAG_TASK: Any | None = None
_CONTEXT_REPORT_STATE: dict[str, Any] = {"value": {}}
_CONTEXT_CACHE_STATE: dict[str, Any] = {
    "policy": context_cache_policy,
    "prefix_hash": None,
}


def initialize_knowledge_base(*args: Any, **kwargs: Any) -> Any:
    """Lazy wrapper so importing this module does not pull in Chroma."""
    from rag import initialize_knowledge_base as _initialize

    return _initialize(*args, **kwargs)


def knowledge_base_signature(*args: Any, **kwargs: Any) -> Any:
    """Lazy wrapper so importing this module does not pull in Chroma."""
    from rag import knowledge_base_signature as _signature

    return _signature(*args, **kwargs)


_LAST_HEADLESS_RESPONSE: str = ""
_TASK_LEASE_HEARTBEAT: asyncio.Task | None = None
_BACKGROUND_TASKS: set[Any] = set()


def _track_background_task(task: Any, label: str) -> Any:
    """Keep a strong reference and observe failures of a background task."""
    _BACKGROUND_TASKS.add(task)

    def _done(completed: Any) -> None:
        _BACKGROUND_TASKS.discard(completed)
        global _TASK_LEASE_HEARTBEAT, _ACTIVE_RAG_TASK
        if _TASK_LEASE_HEARTBEAT is completed:
            _TASK_LEASE_HEARTBEAT = None
        if _ACTIVE_RAG_TASK is completed:
            _ACTIVE_RAG_TASK = None
        if completed.cancelled():
            return
        try:
            exc = completed.exception()
        except Exception:  # noqa: BLE001 - never let the callback raise
            exc = None
        if exc is not None:
            log_event(
                RUN_LOGGER,
                f"{label}_failed",
                level=logging.ERROR,
                exc_info=exc,
            )

    task.add_done_callback(_done)
    return task


def _local_location_refusal(name: str, args: Any, local_session: bool) -> str | None:
    """Explain why a location-revealing call must not run, or None if allowed."""
    if local_session:
        return None
    if name in LOCAL_ONLY_NETWORK_TOOL_NAMES:
        return "Error: Current-location lookup requires the Local provider."
    if name == "get_weather" and not (
        isinstance(args, dict) and str(args.get("location") or "").strip()
    ):
        return (
            "Error: Weather for the current location requires the Local "
            "provider; ask the user for a place name and pass it as 'location'."
        )
    return None


def _print_tool_catalog(
    entries,
    *,
    unavailable_names=frozenset(),
    override_tool_list=OVERRIDE_TOOL_LIST,
):
    from ui.tool_catalog import print_tool_catalog as _render_tool_catalog

    _render_tool_catalog(
        entries,
        unavailable_names=unavailable_names,
        override_tool_list=override_tool_list,
        console=console,
    )


async def authorize_network_research(
    tool_name: str,
    tool_args: dict[str, Any],
    *,
    permission_mode: str = "manual",
    session_consent_state: dict[str, bool] | None = None,
) -> tuple[bool, str]:
    return await _authorize_network_research(
        tool_name,
        tool_args,
        permission_mode=permission_mode,
        enabled=ENABLE_WEB_RESEARCH,
        consent_policy=WEB_RESEARCH_CONSENT,
        internet_check=has_internet_connection,
        console=console,
        is_interactive=lambda: get_tool_context().interactive and sys.stdin.isatty(),
        session_consent_state=session_consent_state,
    )


@dataclass
class _PreflightState:
    tool_tasks: list
    blocked_tool_messages: list
    declined_media_calls: list
    planning_tool_seen: bool
    authorized_planning_searches: dict
    task_action_seen: bool
    tool_call_count: int
    capability_approved: bool = False


async def _preflight_tool_calls(
    *,
    response,
    state: _PreflightState,
    network_consent_state,
    provider_type,
    capabilities,
    planning_only,
    turn_permission_mode,
    tool_call_limit,
    start_time,
    deadline,
    memory,
    planning_research_citations,
    console,
) -> None:
    schema_read_in_batch = any(
        call.get("name") == "read_table_schema" for call in response.tool_calls
    )
    step_deadline = deadline
    for tool_call in response.tool_calls:
        call_name = tool_call.get("name")
        if get_tool_context().task_id and state.task_action_seen:
            state.blocked_tool_messages.append(
                ToolMessage(
                    content=(
                        "Error: Only one action for the active task "
                        "may run per model step. Wait for this "
                        "action's result before proposing another."
                    ),
                    tool_call_id=tool_call.get("id"),
                )
            )
            continue
        if schema_read_in_batch and call_name in {
            "create_skill",
        }:
            state.blocked_tool_messages.append(
                ToolMessage(
                    content=(
                        "Error: Schema reads and database writes "
                        "must be separate model steps. Read the "
                        "destination schema first, then prepare and "
                        "submit the write in a later step."
                    ),
                    tool_call_id=tool_call.get("id"),
                )
            )
            continue
        effective_deadline = step_deadline
        if time.monotonic() >= effective_deadline:
            state.blocked_tool_messages.append(
                ToolMessage(
                    content="Error: Task time budget exhausted; this tool was not run.",
                    tool_call_id=tool_call.get("id"),
                )
            )
            continue
        if (
            call_name == "update_todo_step"
            and str(tool_call.get("args", {}).get("status", "")).lower()
            == "in_progress"
        ):
            step_deadline = time.monotonic() + MAX_TASK_SECONDS
        if tool_call_limit is not None and state.tool_call_count >= tool_call_limit:
            state.blocked_tool_messages.append(
                ToolMessage(
                    content=(
                        "Error: Maximum tool-call budget exhausted; "
                        "this tool was not run."
                    ),
                    tool_call_id=tool_call.get("id"),
                )
            )
            continue
        state.tool_call_count += 1
        _SESSION_STATS.record_tool_call(str(tool_call.get("name") or "unknown"))
        with contextlib.suppress(Exception):  # noqa: BLE001 - UI counter is best effort
            from ui.session_ui import notify_tool_call as _notify_tool_call

            _notify_tool_call()
        network_authorized = False
        media_capture_authorized = False
        # Planning mode no longer limits the model to one planner call per
        # model round; multiple read-only/planner operations may run together.
        if call_name in {"create_task_plan", "revise_task_plan"} and not planning_only:
            state.blocked_tool_messages.append(
                ToolMessage(
                    content=(
                        "Error: Task plans may only be created or "
                        "revised in the user's explicit /plan mode."
                    ),
                    tool_call_id=tool_call.get("id"),
                )
            )
            continue
        if planning_only and call_name not in {
            "read_table_schema",
            "create_task_plan",
            "inspect_task_plan",
            "revise_task_plan",
            "web_search",
            "fetch_webpage",
            "read_local_file",
            "list_directory",
            "search_workspace_files",
            "search_workspace_text",
            "search_workspace_symbols",
            "inspect_workspace_git",
            "ask_user",
        }:
            state.blocked_tool_messages.append(
                ToolMessage(
                    content=(
                        "Error: Planning mode permits planner tools "
                        "and consented web searches only; no other "
                        "research or execution tool ran."
                    ),
                    tool_call_id=tool_call.get("id"),
                )
            )
            continue
        if call_name in LOCAL_MEDIA_TOOL_NAMES:
            if not _device_tools_allowed(provider_type):
                state.blocked_tool_messages.append(
                    ToolMessage(
                        content=(
                            "Error: Media device tools are local-only and "
                            "cannot be used with an Online provider."
                        ),
                        tool_call_id=tool_call.get("id"),
                    )
                )
                continue
            if (
                call_name
                in {
                    "capture_webcam_image",
                    "load_workspace_image",
                    "load_workspace_video",
                }
                and capabilities["vision"] is not True
            ):
                state.blocked_tool_messages.append(
                    ToolMessage(
                        content=(
                            "Error: The selected local model does not "
                            "declare vision support."
                        ),
                        tool_call_id=tool_call.get("id"),
                    )
                )
                continue
            if call_name != "list_microphone_devices":
                media_capture_authorized = (
                    turn_permission_mode == "full"
                    or approve_local_capture(
                        call_name,
                        tool_call.get("args", {}),
                    )
                )
                if not media_capture_authorized:
                    state.declined_media_calls.append(call_name)
                    state.blocked_tool_messages.append(
                        ToolMessage(
                            content=(
                                "Error: Media capture was declined; "
                                "the device was not accessed."
                            ),
                            tool_call_id=tool_call.get("id"),
                        )
                    )
                    continue
        location_refusal = _local_location_refusal(
            call_name,
            tool_call.get("args", {}),
            _device_tools_allowed(provider_type),
        )
        if location_refusal:
            state.blocked_tool_messages.append(
                ToolMessage(
                    content=location_refusal,
                    tool_call_id=tool_call.get("id"),
                )
            )
            continue
        if call_name == "enable_capability" and not await f_integration.gate_capability(
            tool_call, turn_permission_mode, console, state
        ):
            continue
        if call_name in NETWORK_TOOL_NAMES:
            tool_args = tool_call.get("args", {})
            planning_search = planning_only and call_name == "web_search"
            (
                network_authorized,
                refusal,
            ) = await authorize_network_research(
                call_name,
                tool_args,
                permission_mode=("manual" if planning_search else turn_permission_mode),
                session_consent_state=network_consent_state,
            )
            # The authorization probe above is the single connectivity check
            # for this action; do not probe again just to repaint the ribbon.
            if not network_authorized:
                state.blocked_tool_messages.append(
                    ToolMessage(
                        content=refusal,
                        tool_call_id=tool_call.get("id"),
                    )
                )
                continue
            if planning_search:
                state.authorized_planning_searches[str(tool_call.get("id") or "")] = (
                    str(tool_args.get("query") or "")
                )
        execution_options = {
            "network_authorized": network_authorized,
            "local_media_allowed": _device_tools_allowed(provider_type),
            "media_capture_authorized": media_capture_authorized,
            "vision_supported": capabilities["vision"] is True,
            "permission_mode": turn_permission_mode,
        }
        execution_tool_call = tool_call
        if planning_only and call_name in {
            "create_task_plan",
            "revise_task_plan",
        }:
            prior_references = []
            if call_name == "revise_task_plan":
                active_plan = await _load_task(memory, get_tool_context().task_id)
                if active_plan:
                    prior_references = active_plan["plan"].get(
                        "research_references",
                        [],
                    )
            execution_tool_call = {
                **tool_call,
                "args": {
                    **tool_call.get("args", {}),
                    "research_references": list(
                        dict.fromkeys(prior_references + planning_research_citations)
                    )[:10],
                },
            }
        task_id = get_tool_context().task_id
        if task_id:
            state.task_action_seen = True
            state.tool_tasks.append(
                _execute_task_tool_call(
                    memory,
                    task_id,
                    get_tool_context().runtime_owner_id or "",
                    execution_tool_call,
                    **execution_options,
                )
            )
        else:
            state.tool_tasks.append(
                execute_tool_call(
                    execution_tool_call,
                    **execution_options,
                )
            )


async def _record_tool_batch(
    *, memory, session_id, turn_id, calls, tool_messages
) -> None:
    """Persist each executed or blocked tool call; never fail the turn."""
    from .tool_history import record_tool_call

    calls_by_id = {str(call.get("id") or ""): call for call in (calls or [])}
    for message in tool_messages:
        call = calls_by_id.get(str(getattr(message, "tool_call_id", "") or "")) or {}
        result = _visible_chunk_text(getattr(message, "content", ""))
        try:
            await asyncio.to_thread(
                record_tool_call,
                memory=memory,
                session_id=session_id,
                turn_id=turn_id,
                tool_name=str(call.get("name") or "unknown"),
                arguments=call.get("args") or {},
                result=result,
                ok=not _tool_result_is_error(result),
            )
        except Exception:  # noqa: BLE001 - a storage failure must not hide the tool result
            log_event(
                RUN_LOGGER,
                "tool.record_failed",
                level=logging.WARNING,
                exc_info=True,
            )


async def _execute_tool_batch(
    *,
    response,
    session_id,
    tool_tasks,
    blocked_tool_messages,
    declined_media_calls,
    authorized_planning_searches,
    planning_research_citations,
    messages,
    provider_type,
    planning_only,
    deadline,
    console,
    memory=None,
):
    if tool_tasks:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            tool_messages = [
                ToolMessage(
                    content="Error: Task time budget exhausted; completion is unknown.",
                    tool_call_id=call.get("id"),
                )
                for call in response.tool_calls
                if call.get("name") not in NETWORK_TOOL_NAMES
                or call.get("id")
                not in {message.tool_call_id for message in blocked_tool_messages}
            ]
        else:
            tool_batch_started = time.monotonic()
            console.print(
                f"[dim][Processing][/dim] Running "
                f"{len(tool_tasks)} tool action(s); approval "
                "prompts may appear."
            )
            try:
                tool_messages = await asyncio.wait_for(
                    asyncio.gather(*tool_tasks),
                    timeout=remaining,
                )
            except TimeoutError:
                timed_out_calls = [
                    {
                        "tool": str(call.get("name") or "unknown"),
                        "call_id": str(call.get("id") or ""),
                    }
                    for call in response.tool_calls
                    if call.get("id")
                    not in {message.tool_call_id for message in blocked_tool_messages}
                ]
                log_event(
                    RUN_LOGGER,
                    "tool.batch_timeout",
                    level=logging.ERROR,
                    session_id=session_id,
                    turn_index=_SESSION_STATS.turns + 1,
                    tool_calls=timed_out_calls,
                )
                tool_messages = [
                    ToolMessage(
                        content=(
                            "Error: Tool execution exceeded the task time budget. "
                            "Its final side effects may be unknown; verify before retrying."
                        ),
                        tool_call_id=call.get("id"),
                    )
                    for call in response.tool_calls
                    if call.get("id")
                    not in {message.tool_call_id for message in blocked_tool_messages}
                ]
            tool_batch_elapsed = time.monotonic() - tool_batch_started
            if tool_batch_elapsed >= 2:
                console.print(
                    f"[dim][Completed][/dim] Tool actions in {tool_batch_elapsed:.1f}s."
                )
    else:
        tool_messages = []
    for tool_message in tool_messages:
        result_text = _visible_chunk_text(tool_message.content)
        if not _tool_result_is_error(result_text):
            tool_call = next(
                (
                    call
                    for call in response.tool_calls
                    if call.get("id") == tool_message.tool_call_id
                ),
                None,
            )
            if tool_call is not None:
                _display_tool_result(
                    str(tool_call.get("name", "unknown")),
                    result_text,
                )
    if planning_only and authorized_planning_searches:
        for tool_result in tool_messages:
            if tool_result.tool_call_id not in authorized_planning_searches:
                continue
            result_text = _visible_chunk_text(tool_result.content)
            if result_text.casefold().startswith(("error", "web search failed")):
                continue
            for citation in _planning_search_citations(result_text):
                if (
                    citation not in planning_research_citations
                    and len(planning_research_citations) < 10
                ):
                    planning_research_citations.append(citation)
    messages.extend(blocked_tool_messages + tool_messages)
    if memory is not None and (blocked_tool_messages or tool_messages):
        await _record_tool_batch(
            memory=memory,
            session_id=session_id,
            turn_id=get_tool_context().turn_id,
            calls=response.tool_calls,
            tool_messages=blocked_tool_messages + tool_messages,
        )
    if declined_media_calls:
        console.print(
            "Local media access was not permitted; no capture or file load occurred."
        )
        if len(declined_media_calls) == len(response.tool_calls):
            devices = " and ".join(
                sorted(
                    {
                        {
                            "capture_webcam_image": "webcam",
                            "load_workspace_image": "workspace image",
                            "load_workspace_video": "workspace video",
                            "transcribe_workspace_audio": "workspace audio",
                            "record_microphone_audio": "microphone",
                        }.get(name, "local media")
                        for name in declined_media_calls
                    }
                )
            )
            response = AIMessage(
                content=(
                    f"I did not access the {devices} because "
                    "permission was not granted. No capture was made."
                )
            )
            return response, True
    webcam_error = _local_image_input_error(
        response.tool_calls,
        blocked_tool_messages + tool_messages,
    )
    if webcam_error is not None:
        response = AIMessage(content=f"Local image input failed: {webcam_error}")
        return response, True
    if provider_type == "local":
        _append_captured_images_from_tool_results(
            messages,
            tool_messages,
        )
    if time.monotonic() >= deadline:
        response = AIMessage(
            content="The task execution budget was exhausted. "
            "Tool results may be incomplete; the requested outcome "
            "was not verified."
        )
        return response, True
    return response, False


def _select_permission_mode(interactive: bool = True) -> str:
    return _select_permission_mode_impl(
        AGENT_PERMISSION_MODE,
        console,
        lambda: interactive,
    )


async def _run_tool_call(name: Any, args: Any, tool_func: Any) -> Any:
    """Invoke one tool, returning an error result instead of raising.

    A tool can fail in any way: a provider SDK raising a bare ``Exception``, a
    ``JSONDecodeError``, a ``KeyError`` from malformed arguments. None of those
    is a reason to abort the turn, so the failure is logged with a reference id
    and handed back to the model as an error result it can recover from.
    Cancellation and interrupts are not tool failures and still propagate.
    """
    try:
        with approved_tool_invocation():
            if hasattr(tool_func, "ainvoke"):
                coro = tool_func.ainvoke(args)
            else:
                coro = asyncio.to_thread(tool_func.invoke, args)
            from tools.tool_timeouts import get_tool_timeout

            timeout = get_tool_timeout(str(name or ""))
            try:
                return await asyncio.wait_for(coro, timeout=timeout)
            except TimeoutError:
                reference_id = uuid.uuid4().hex[:8]
                log_event(
                    RUN_LOGGER,
                    "tool.timeout",
                    level=logging.ERROR,
                    reference_id=reference_id,
                    tool=str(name or "unknown"),
                    timeout_seconds=timeout,
                )
                return (
                    f"Error executing tool {name}: timed out after "
                    f"{timeout} seconds (reference {reference_id}; "
                    "verify possible side effects before retrying)."
                )
    except Exception as exc:  # noqa: BLE001 - a tool failure must not end the turn
        reference_id = uuid.uuid4().hex[:8]
        log_event(
            RUN_LOGGER,
            "tool.execution_failed",
            level=logging.ERROR,
            reference_id=reference_id,
            tool=str(name or "unknown"),
            error_type=type(exc).__name__,
            exc_info=True,
            redactions=_tool_log_redactions(args),
        )
        return (
            f"Error executing tool {name}: {exc} "
            f"(reference {reference_id}; verify possible side effects "
            "before retrying)."
        )


async def execute_tool_call(
    tool_call: dict,
    *,
    network_authorized: bool = False,
    local_media_allowed: bool = False,
    media_capture_authorized: bool = False,
    vision_supported: bool = False,
    permission_mode: str = "auto",
    max_output_chars: int = MAX_TOOL_OUTPUT_CHARS,
) -> ToolMessage:
    tool_started = time.monotonic()
    name = str(tool_call.get("name") or "")
    args = tool_call.get("args", {})
    call_id = tool_call.get("id")
    safe_args = _redact_tool_arguments(args)
    log_event(
        RUN_LOGGER,
        "tool.started",
        tool=str(name or "unknown"),
        call_id=str(call_id or ""),
    )
    console.print(
        f"[warning][Tool Execution][/warning] Calling '{name}' "
        f"with argument summary: {safe_args if isinstance(safe_args, dict) else type(args).__name__}"
    )
    get_event_bus().emit(
        ToolStarted(
            call_id=str(call_id or ""),
            tool_name=str(name or ""),
            args_summary=str(safe_args),
            started_at=tool_started,
        )
    )
    _pre_hook_block_reason = evaluate_pre_tool_hooks(
        name, args, SandboxManager.get_root_or_none()
    )[0]
    if _pre_hook_block_reason:
        return ToolMessage(
            content=f"Error: Tool call blocked by hook: {_pre_hook_block_reason}",
            tool_call_id=call_id,
        )
    tool_func = AVAILABLE_TOOLS.get(name)
    _permission_rule_decision, _permission_rule = _evaluate_permission_rules(
        PERMISSION_ALLOW_RULES, PERMISSION_DENY_RULES, name, args
    )
    _permission_rule_denied = _permission_rule_decision == "deny"
    _permission_rule_allowed = _permission_rule_decision == "allow"
    if _permission_rule_denied:
        result = f"Error: Tool call denied by permission rule: {_permission_rule}"
    elif name in LOCAL_MEDIA_TOOL_NAMES and not local_media_allowed:
        result = (
            "Error: Local media tools are available only in an explicitly "
            "selected local-model session."
        )
    elif (
        name
        in {
            "capture_webcam_image",
            "load_workspace_image",
            "load_workspace_video",
        }
        and not vision_supported
    ):
        result = (
            "Error: Image input is unavailable because this model does not "
            "declare vision support."
        )
    elif (
        name in LOCAL_MEDIA_TOOL_NAMES
        and name != "list_microphone_devices"
        and not media_capture_authorized
    ):
        result = "Error: Explicit media capture authorization was not provided."
    elif refusal := _local_location_refusal(name, args, local_media_allowed):
        result = refusal
    elif name in NETWORK_TOOL_NAMES and (
        not ENABLE_WEB_RESEARCH
        or WEB_RESEARCH_CONSENT == "never"
        or not network_authorized
    ):
        result = "Error: Network tool call was not authorized; no request was made."
    elif name in {
        "delete_chat_history_from_sqlite",
        "delete_chat_history_entry_from_sqlite",
    }:
        if not (get_tool_context().interactive and sys.stdin.isatty()):
            result = "Error: Deleting SQLite history requires interactive confirmation."
        else:
            if name == "delete_chat_history_entry_from_sqlite":
                entry_id = args.get("entry_id")
                scope = args.get("session_id", "")
                approval = (
                    console.input(
                        f"[error]Delete the reviewed SQLite history entry {entry_id} "
                        f"from session '{scope}'? Type 'delete {entry_id}' to confirm: [/error]"
                    )
                    .strip()
                    .lower()
                )
                confirmed = approval == f"delete {entry_id}"
            else:
                scope = args.get("session_id") or "all sessions"
                approval = (
                    console.input(
                        f"[error]Type 'delete' to delete chat history for {scope}: [/error]"
                    )
                    .strip()
                    .lower()
                )
                confirmed = approval == "delete"
            if not confirmed:
                result = (
                    "Error: Chat history deletion was declined; no data was removed."
                )
            else:
                result = await _run_tool_call(name, args, tool_func)
    elif (
        _tool_needs_permission(
            name,
            permission_mode,
            network_authorized=network_authorized,
            network_tool_names=NETWORK_TOOL_NAMES,
            mcp_tool_names=MCP_TOOL_NAMES,
            mcp_auto_approve_tools=MCP_AUTO_APPROVE_TOOLS,
        )
        and not (name in LOCAL_MEDIA_TOOL_NAMES and media_capture_authorized)
        and not _permission_rule_allowed
        and name not in _ALWAYS_ALLOWED_TOOLS
    ):
        if not (get_tool_context().interactive and sys.stdin.isatty()):
            result = (
                "Error: This tool requires interactive approval and was not run. "
                "Re-run with --permission-mode full to allow it."
            )
        else:
            description = getattr(tool_func, "description", "") if tool_func else ""
            approved = await _prompt_tool_approval(
                console=console,
                name=name,
                description=description,
                safe_args=safe_args,
                on_always_allow=_ALWAYS_ALLOWED_TOOLS.add,
            )
            if not approved:
                result = "Error: Tool invocation was declined; no action was taken."
            else:
                result = await _run_tool_call(name, args, tool_func)
    elif tool_func:
        result = await _run_tool_call(name, args, tool_func)
    else:
        result = f"Error: Tool {name} not found."
    result_text = _redact_sensitive_values(str(result), args)
    has_error = _tool_result_is_error(result_text)
    if len(result_text) > max_output_chars:
        result_text = result_text[:max_output_chars] + (
            "\n[Tool output truncated by configured limit.]"
        )
    if has_error:
        reflection_suffix = (
            "\n[System Reflection Prompt]: Your execution encountered an "
            "error/traceback. Analyze why it failed, correct your approach, "
            "and try again."
        )
        reflection_suffix = reflection_suffix[:max_output_chars]
        if len(result_text) + len(reflection_suffix) > max_output_chars:
            truncation_note = "\n[Tool output truncated.]"
            available = max(0, max_output_chars - len(reflection_suffix))
            if available >= len(truncation_note):
                result_text = (
                    result_text[: available - len(truncation_note)] + truncation_note
                )
            else:
                result_text = result_text[:available]
        _display_tool_error(str(name), result_text)
        console.print(
            "[warning][Reflection Loop] Tool error details were returned to the "
            "model for recovery.[/warning]"
        )
        result_text += reflection_suffix
    tool_event = "tool.failed" if has_error else "tool.completed"
    log_event(
        RUN_LOGGER,
        tool_event,
        level=logging.WARNING if has_error else logging.INFO,
        tool=name,
        call_id=str(call_id or ""),
        outcome="error" if has_error else "success",
        elapsed_seconds=round(time.monotonic() - tool_started, 3),
        output_character_count=len(result_text),
    )
    _hook_output = collect_post_tool_hook_output(
        tool_name=name, tool_args=args, workspace_root=SandboxManager.get_root_or_none()
    )
    if _hook_output:
        result_text += "\n\n[Post-tool checks]\n" + _hook_output
    get_event_bus().emit(
        ToolFinished(
            call_id=str(call_id or ""),
            status="ok",
            duration=time.monotonic() - tool_started,
            output_size=len(result_text),
        )
    )
    return ToolMessage(content=result_text, tool_call_id=call_id)


async def _execute_task_tool_call(
    memory: PersistentMemory,
    task_id: str,
    owner_id: str,
    tool_call: dict,
    **execution_options: Any,
) -> ToolMessage:
    """Journal a task-bound action before execution and persist only digests."""
    call_id = str(tool_call.get("id") or "")
    try:
        action_id = await asyncio.to_thread(
            memory.begin_task_action,
            task_id,
            owner_id,
            call_id,
            str(tool_call.get("name") or ""),
            tool_call.get("args", {}),
            lease_seconds=int(TASK_LEASE_SECONDS),
        )
    except (ValueError, sqlite3.Error, OSError) as exc:
        error_details = (
            "Task action was not run because journaling failed: "
            f"{type(exc).__name__}: {exc}"
        )
        _display_tool_error(str(tool_call.get("name") or ""), error_details)
        return ToolMessage(
            content=f"Error: {error_details}",
            tool_call_id=call_id,
        )
    try:
        with logging_context(task_id=task_id):
            result = await execute_tool_call(tool_call, **execution_options)
    except BaseException:  # noqa: BLE001 - journals an unknown outcome for any failure, including cancellation
        try:
            await asyncio.shield(
                asyncio.to_thread(
                    memory.finish_task_action,
                    action_id,
                    "outcome_unknown",
                )
            )
        except (ValueError, sqlite3.Error, OSError) as journal_error:
            log_event(
                RUN_LOGGER,
                "task.action_outcome_journaling_failed",
                level=logging.ERROR,
                task_id=task_id,
                action_id=action_id,
                error_type=type(journal_error).__name__,
                exc_info=True,
            )
        raise
    result_text = str(result.content)
    lowered_result = result_text.casefold()
    outcome_status = (
        "outcome_unknown"
        if "error executing tool" in lowered_result
        or "completion is unknown" in lowered_result
        or "side effects may be unknown" in lowered_result
        else "outcome_observed"
    )
    outcome_digest = hashlib.sha256(result_text.encode("utf-8")).hexdigest()
    try:
        await asyncio.to_thread(
            memory.finish_task_action,
            action_id,
            outcome_status,
            outcome_digest,
        )
    except (ValueError, sqlite3.Error, OSError) as exc:
        warning = (
            f"Warning: the tool returned, but its outcome could not be journaled "
            f"({type(exc).__name__}: {exc}). Treat the action as unresolved and "
            "verify before retrying."
        )
        _display_tool_error(str(tool_call.get("name") or ""), warning)
        return ToolMessage(
            content=f"{result_text}\n{warning}",
            tool_call_id=call_id,
        )
    return result


async def _prepare_session(
    *,
    verbose_startup: bool = False,
    resume_session: str | None = None,
    continue_session: bool = False,
    non_interactive: bool = False,
    interactive: bool = True,
    input_provider=None,
    permission_mode: str | None = None,
) -> SessionSetup | None:
    """Discover local resources, open memory and build the session state."""
    global _ACTIVE_MEMORY, _SESSION_INFO, _TASK_LEASE_HEARTBEAT
    _SESSION_STATS.reset()
    _SESSION_INFO.clear()
    if not non_interactive and (not interactive or not sys.stdin.isatty()):
        console.print(
            "[error]Private Agent requires an interactive terminal. "
            "Run it from a terminal session.[/error]"
        )
        return None
    try:
        return await _build_session_setup(
            verbose_startup=verbose_startup,
            resume_session=resume_session,
            continue_session=continue_session,
            non_interactive=non_interactive,
            interactive=interactive,
            input_provider=input_provider,
            permission_mode=permission_mode,
        )
    except BaseException:  # noqa: BLE001 - startup cleanup must also run for cancellation, then re-raises
        await _discard_session_startup()
        raise


def _apply_sandbox_network_permission(
    configured_default: object = None,
    environ=None,
) -> bool:
    """Apply the sandbox network policy during startup, failing closed."""
    default = (
        SANDBOX_NETWORK_DEFAULT if configured_default is None else configured_default
    )
    environment = os.environ if environ is None else environ
    try:
        if "PRIVATE_AGENT_SANDBOX_NETWORK" in environment:
            # An explicitly set but empty/ambiguous value must fail closed.
            enabled = SandboxManager._coerce_network_permission(
                environment["PRIVATE_AGENT_SANDBOX_NETWORK"]
            )
        else:
            enabled = SandboxManager._coerce_network_permission(default)
        return SandboxManager.set_network_allowed(enabled)
    except (TypeError, ValueError, RuntimeError, OSError) as exc:
        console.print(
            "[warning][Sandbox] Invalid sandbox network configuration; "
            f"network access remains disabled: {exc}[/warning]"
        )
        return SandboxManager.disable_network()


async def _build_session_setup(
    *,
    verbose_startup: bool = False,
    resume_session: str | None = None,
    continue_session: bool = False,
    non_interactive: bool = False,
    interactive: bool = True,
    input_provider=None,
    permission_mode: str | None = None,
) -> SessionSetup:
    """Create the memory, RAG index, skills and provider state for a session."""
    global _ACTIVE_MEMORY, _TASK_LEASE_HEARTBEAT
    startup_started = time.monotonic()
    _input = input_provider if input_provider is not None else console.input
    from ui.config_flow import ConfigStep, ConfigurationController

    configuration = ConfigurationController(console)
    invocation_root = pathlib.Path.cwd()
    project_resources = discover_project_resources(invocation_root)
    rag_docs_default = (
        str(project_resources.rag)
        if project_resources.rag is not None
        else RAG_DOCS_DEFAULT
    )
    skills_folder_default = (
        str(project_resources.skills)
        if project_resources.skills is not None
        else SKILLS_FOLDER_DEFAULT
    )
    if any(
        (
            project_resources.workspace,
            project_resources.rag,
            project_resources.skills,
        )
    ):
        discovered = []
        for label, folder in (
            ("workspace", project_resources.workspace),
            ("RAG", project_resources.rag),
            ("skills", project_resources.skills),
        ):
            if folder is not None:
                discovered.append(f"{label}: {folder}")
        console.print(
            "[success][Project folders][/success] Auto-detected "
            + " | ".join(discovered)
        )
    local_runtimes = await asyncio.to_thread(_discover_available_local_runtimes)
    from .providers.debug_model import debug_local_runtime, debug_model_enabled

    if debug_model_enabled():
        local_runtimes = [debug_local_runtime(), *local_runtimes]
        console.print(
            "[info][Debug model][/info] You type each model reply; tools, "
            "permissions and memory behave as in a normal run."
        )
    log_event(
        RUN_LOGGER,
        "providers.local_discovery_completed",
        runtime_count=len(local_runtimes),
        runtime_kinds=[runtime.kind for runtime in local_runtimes],
    )
    if local_runtimes:
        names = ", ".join(runtime.name for runtime in local_runtimes)
        console.print(
            f"[bold success][Local runtimes][/bold success] "
            f"{len(local_runtimes)} found ({names})."
        )
        if verbose_startup:
            for runtime_index, runtime in enumerate(local_runtimes, 1):
                console.print(
                    f"  [info]{runtime_index}.[/info] {runtime.name} "
                    f"({len(runtime.models)} chat model(s)) — {runtime.base_url}"
                )
                if runtime.models:
                    console.print("     Models: " + ", ".join(runtime.models))
                else:
                    console.print("     No chat models are currently advertised.")
    else:
        console.print(
            "[warning]No local runtimes found to proceed with local inference. "
            "Online configuration is available.[/warning]"
        )
    if verbose_startup:
        from ui.startup import startup_section

        console.print(
            startup_section(
                "Configuration",
                (
                    ("Config file", CONFIG_FILE_PATH.resolve()),
                    ("RAG documents", rag_docs_default or "not configured"),
                    ("RAG index", RAG_INDEX_PATH),
                    ("Skills", skills_folder_default or "not configured"),
                ),
            )
        )
    import code_tasks as code_tasks_module

    isolation_warning = code_tasks_module.isolation_unavailable_reason()
    if verbose_startup:
        if isolation_warning:
            console.print(
                "[warning][Platform limitation][/warning] Shell execution, isolated "
                f"project tests, and stdio MCP servers are disabled: {isolation_warning}"
            )
        else:
            console.print(
                "[success][Platform capability][/success] OS-isolated command "
                "execution is available."
            )
        console.print(
            f"[bold success][Online Research][/bold success] "
            f"{'enabled; consent policy: ' + WEB_RESEARCH_CONSENT if ENABLE_WEB_RESEARCH else 'disabled'}"
        )
    memory = await asyncio.to_thread(PersistentMemory, db_path=DEFAULT_DB_PATH)
    _ACTIVE_MEMORY = memory
    from tools.shell import cleanup_stale_background_outputs

    cleaned_outputs = await asyncio.to_thread(cleanup_stale_background_outputs)
    if cleaned_outputs:
        log_event(
            RUN_LOGGER,
            "background.cleaned_outputs",
            cleaned_files=cleaned_outputs,
        )
    recovered_actions = await asyncio.to_thread(
        memory.reconcile_task_actions_after_restart
    )
    if recovered_actions:
        console.print(
            "[warning][Task recovery][/warning] Marked "
            f"{recovered_actions} orphaned action(s) as outcome unknown. "
            "Review and verify them before retrying."
        )
    if verbose_startup:

        def _saved_counts() -> tuple[int, int, int, int]:
            return (
                memory.count_conversation_messages(),
                memory.count_conversation_sessions(),
                memory.count_episodic_memories(),
                memory.count_registered_skill_files(),
            )

        (
            saved_messages,
            saved_sessions,
            saved_episodes,
            saved_skill_files,
        ) = await asyncio.to_thread(_saved_counts)
        if any((saved_messages, saved_sessions, saved_episodes, saved_skill_files)):
            console.print(
                f"[info][SQLite memory][/info] File: {memory.db_path}; "
                f"{saved_messages} saved conversation message(s) "
                f"across {saved_sessions} session(s); "
                f"{saved_episodes} episodic summary/summaries; "
                f"{saved_skill_files} session-linked skill file(s)."
            )
    stale_task_ids = await asyncio.to_thread(
        memory.mark_stale_tasks, TASK_STALE_AFTER_DAYS
    )
    if stale_task_ids:
        console.print(
            "[warning][Task recovery][/warning] Marked "
            f"{len(stale_task_ids)} stale task(s) for review and cleared their "
            "old approvals. Nothing was deleted."
        )
    if verbose_startup:
        task_plans, approved_task_plans = await asyncio.to_thread(
            memory.count_task_plans
        )
        if task_plans:
            console.print(
                "[info][Saved plans][/info] "
                f"{task_plans} total | {approved_task_plans} approved | "
                f"{task_plans - approved_task_plans} not approved — "
                "use `/tasks` to review or proceed."
            )
    _tool_context = get_tool_context()
    _tool_context.db_path = os.path.abspath(DEFAULT_DB_PATH)
    set_tool_context(_tool_context)
    for server_name, server_config in MCP_SERVERS.items():
        if server_config.get("transport", "stdio") == "stdio" and isolation_warning:
            console.print(
                f"[warning][MCP warning] Skipping stdio server '{server_name}': "
                f"{isolation_warning}[/warning]"
            )
            continue
        mcp_started = time.monotonic()
        try:
            try:
                status_ctx = console.status(
                    f"[bold info]Connecting to MCP server {server_name}...[/bold info]"
                )
            except AttributeError, TypeError, ValueError:
                status_ctx = None
            if status_ctx is not None:
                with status_ctx:
                    discovered_tools = await load_configured_mcp_tools(
                        server_name,
                        server_config,
                    )
            else:
                discovered_tools = await load_configured_mcp_tools(
                    server_name,
                    server_config,
                )
            mcp_elapsed = time.monotonic() - mcp_started
            if mcp_elapsed >= 2:
                console.print(
                    f"[dim][Completed][/dim] MCP discovery for {server_name} "
                    f"in {mcp_elapsed:.1f}s."
                )
            for mcp_tool in discovered_tools:
                tool_name = getattr(mcp_tool, "name", None)
                if not tool_name:
                    console.print(
                        f"[warning][MCP warning] Server '{server_name}' returned a tool without a name; skipped.[/warning]"
                    )
                elif tool_name in AVAILABLE_TOOLS:
                    console.print(
                        f"[warning][MCP warning] Tool name '{tool_name}' from '{server_name}' "
                        "conflicts with an existing tool; skipped.[/warning]"
                    )
                else:
                    AVAILABLE_TOOLS[tool_name] = mcp_tool
                    MCP_TOOL_NAMES.add(tool_name)
                    MCP_TOOL_SOURCES[tool_name] = server_name
                    MCP_TOOL_TRANSPORTS[tool_name] = server_config.get(
                        "transport", "stdio"
                    )
            if verbose_startup:
                console.print(
                    f"[success][MCP][/success] Loaded {len(discovered_tools)} "
                    f"tool(s) from '{server_name}'."
                )
        except Exception as exc:  # noqa: BLE001 - third-party MCP transport errors vary; isolate one server
            reference_id = uuid.uuid4().hex[:8]
            console.print(
                f"[error][MCP error][/error] Could not load {server_name} "
                f"({type(exc).__name__}; reference {reference_id}). "
                "Check its transport, command or endpoint configuration."
            )
            log_event(
                RUN_LOGGER,
                "mcp.server_load_failed",
                level=logging.ERROR,
                reference_id=reference_id,
                server=server_name,
                elapsed_seconds=round(time.monotonic() - mcp_started, 3),
                error_type=type(exc).__name__,
                exc_info=True,
            )
        else:
            log_event(
                RUN_LOGGER,
                "mcp.server_loaded",
                server=server_name,
                tool_count=len(discovered_tools),
                elapsed_seconds=round(time.monotonic() - mcp_started, 3),
            )
    from providers.selection import requested_workspace
    from ui.config_flow import resolve_workspace_path

    workspace_input = resolve_workspace_path(
        console,
        configuration,
        flagged=requested_workspace() or "",
        project_workspace=project_resources.workspace,
        default=WORKSPACE_ROOT_DEFAULT,
        invocation_root=invocation_root,
        input_fn=_input,
    )
    SandboxManager.set_root(workspace_input)
    SandboxManager.set_approved_extra_folders(APPROVED_EXTRA_FOLDERS)
    _apply_sandbox_network_permission()
    configuration.complete_step(ConfigStep.WORKSPACE)
    if verbose_startup:
        console.print(
            f"[bold success][Security][/bold success] Workspace root locked to: "
            f"{SandboxManager.get_root()}"
        )
    from providers.selection import requested_rag
    from ui.config_flow import resolve_rag_path

    docs_input = resolve_rag_path(
        console,
        configuration,
        flagged=requested_rag() or "",
        project_rag=project_resources.rag,
        default=rag_docs_default or "",
        workspace=workspace_input,
        invocation_root=invocation_root,
        input_fn=_input,
    )
    # Defer the whole knowledge-base startup (embedding/reranker route
    # resolution, model loading and indexing) until the user confirms
    # entering the chat.  A reconfigure pass must not touch the index.
    vectorstore = None
    is_rag_active = False
    rag_signature = None
    rag_task = None
    rag_last_check = 0.0
    rag_pending = bool(docs_input)
    configuration.complete_step(ConfigStep.RAG_RUNTIME)
    skills_folder_input = (
        skills_folder_default
        if skills_folder_default
        else _input(
            "[info]Enter path to skills folder containing .md files "
            "(Press Enter for none): [/info]"
        ).strip()
    )
    if (
        CONVERSATION_RETENTION_DAYS
        or EPISODE_RETENTION_DAYS
        or REGISTERED_SKILL_RETENTION_DAYS
    ):
        await asyncio.to_thread(
            _prune_memory_retention,
            memory,
            conversation_days=CONVERSATION_RETENTION_DAYS,
            episode_days=EPISODE_RETENTION_DAYS or CONVERSATION_RETENTION_DAYS,
            skill_days=REGISTERED_SKILL_RETENTION_DAYS,
            skills_directory=skills_folder_input or None,
        )
    loaded_skills = (
        await asyncio.to_thread(load_skills_from_folder, skills_folder_input)
        if skills_folder_input
        else {}
    )
    _tool_context = get_tool_context()
    _tool_context.skill_directory = (
        os.path.abspath(os.path.expanduser(skills_folder_input))
        if skills_folder_input
        else None
    )
    _tool_context.skill_registry = loaded_skills
    set_tool_context(_tool_context)
    if loaded_skills and verbose_startup:
        console.print(
            f"[bold success][Skills Loaded][/bold success] Successfully loaded {len(loaded_skills)} markdown skill profile(s)."
        )
    elif not loaded_skills and verbose_startup:
        console.print(
            "[warning][Skills Mode][/warning] No skills folder specified or found. Running in plain agent mode."
        )
    has_skills = len(loaded_skills) > 0
    if has_skills and is_rag_active:
        mode_label = "[info]Skilled Private Agent[/info]"
    elif has_skills:
        mode_label = "[info]Skilled Agent[/info]"
    elif is_rag_active:
        mode_label = "[info]Private Agent[/info]"
    else:
        mode_label = "[info]Agent[/info]"
    if verbose_startup:
        console.print(
            f"[bold success][Runtime Mode][/bold success] "
            f"Active Mode Indicator: {mode_label}"
        )
    log_event(
        RUN_LOGGER,
        "agent.startup_completed",
        elapsed_seconds=round(time.monotonic() - startup_started, 3),
        mcp_server_count=len(MCP_SERVERS),
        rag_enabled=is_rag_active,
    )
    configuration.enter_step(
        ConfigStep.SESSION_PERMISSIONS,
        "Select a saved session and the tool permission policy.",
    )
    from ui.config_flow import choose_session_for_configuration

    selected_session = choose_session_for_configuration(
        console,
        configuration,
        memory,
        interactive=interactive,
        resume_session=resume_session,
        continue_session=continue_session,
        input_fn=_input,
    )
    if selected_session:
        resume_session = selected_session
    resume_prompt = (
        (
            lambda latest: _input(
                confirm_prompt_text(
                    f"Resume latest session '{latest}'?", default=True, level="info"
                )
            )
        )
        if interactive and not configuration.enabled
        else None
    )
    from ui.console import confirm_prompt_text

    session_id = resolve_session_id(
        memory,
        resume_session=resume_session,
        continue_session=continue_session,
        prompt=resume_prompt,
    )
    _tool_context = get_tool_context()
    _tool_context.skill_session_id = session_id
    _tool_context.session_id = session_id
    set_tool_context(_tool_context)
    _tool_context = get_tool_context()
    _tool_context.runtime_owner_id = uuid.uuid4().hex
    _tool_context.task_session_id = session_id
    _tool_context.task_id = None
    set_tool_context(_tool_context)
    if (
        await asyncio.to_thread(
            take_over_session_task_lease,
            memory,
            session_id,
            _tool_context.runtime_owner_id,
        )
        == "held"
    ):
        console.print(
            "[warning][Task lease warning] This session's active plan is still "
            "owned by another running process; task actions wait until it "
            "releases or expires.[/warning]"
        )
    network_consent_state: dict[str, bool] = {}
    _TASK_LEASE_HEARTBEAT = _track_background_task(
        asyncio.create_task(_maintain_task_lease(memory, session_id)),
        "_maintain_task_lease",
    )
    thinking_enabled = THINKING_TOGGLE_DEFAULT
    thinking_effort = THINKING_EFFORT_DEFAULT
    if permission_mode is not None:
        _permission_mode = permission_mode
    else:
        from providers.selection import requested_mode

        flagged_mode = requested_mode()
        if flagged_mode and flagged_mode in {"manual", "auto", "full", "monitored"}:
            _permission_mode = flagged_mode
            console.print(
                f"[success][Mode flag][/success] Using {flagged_mode} permission mode."
            )
        else:
            if flagged_mode:
                console.print(
                    f"[warning][Mode flag][/warning] '{flagged_mode}' is not a valid "
                    "permission mode; choosing interactively."
                )
            _permission_mode = _select_permission_mode(interactive=interactive)
    permission_mode = await _enforce_full_mode_impl(
        _permission_mode, console, lambda: interactive and not non_interactive
    )
    configuration.complete_step(ConfigStep.SESSION_PERMISSIONS)
    if verbose_startup:
        console.print(f"[info][Agent Permission Mode][/info] {permission_mode.title()}")
    safe_run_session_start_hooks(
        hooks=load_hooks(
            merge_project_config(load_or_create_config(), SandboxManager.get_root())
        ),
        workspace_root=SandboxManager.get_root(),
        session_id=session_id,
    )
    return SessionSetup(
        memory=memory,
        local_runtimes=local_runtimes,
        isolation_warning=isolation_warning,
        vectorstore=vectorstore,
        docs_input=docs_input,
        is_rag_active=is_rag_active,
        rag_signature=rag_signature,
        rag_last_check=rag_last_check,
        rag_task=rag_task,
        skills_folder_input=skills_folder_input,
        loaded_skills=loaded_skills,
        mode_label=mode_label,
        session_id=session_id,
        network_consent_state=network_consent_state,
        thinking_enabled=thinking_enabled,
        thinking_effort=thinking_effort,
        permission_mode=permission_mode,
        configuration=configuration,
        workspace_enabled=True,
        rag_enabled=bool(docs_input),
        rag_detail=("" if not rag_pending else "index pending confirmation"),
        rag_pending=rag_pending,
        workspace_label=str(SandboxManager.get_root()),
        rag_label=docs_input,
    )


async def _discard_session_startup() -> None:
    """Release whatever a failed startup already opened."""
    global _ACTIVE_MEMORY, _TASK_LEASE_HEARTBEAT, _ACTIVE_RAG_TASK
    heartbeat, _TASK_LEASE_HEARTBEAT = _TASK_LEASE_HEARTBEAT, None
    rag_task, _ACTIVE_RAG_TASK = _ACTIVE_RAG_TASK, None
    if rag_task is not None and not rag_task.done():
        rag_task.cancel()
        await asyncio.gather(rag_task, return_exceptions=True)
    if heartbeat is not None:
        heartbeat.cancel()
        await asyncio.gather(heartbeat, return_exceptions=True)
    memory, _ACTIVE_MEMORY = _ACTIVE_MEMORY, None
    if memory is not None:
        memory.close()


# Default for monkeypatch/attribute access; config-level value is resolved
# dynamically by thinking_availability.
THINKING_OVERRIDE = False


if TYPE_CHECKING:
    from agent.command_dispatch import (
        dispatch_scroll_command,
        dispatch_session_command,
        handle_scroll_command,
        handle_session_command,
    )  # noqa: F401
    from agent.interactive import (
        format_help as _format_interactive_help,
        include_file_context,
        include_folder_context,
        load_custom_slash_commands,
        prompt_user_input,
    )  # noqa: F401
    from agent.learning import _record_code_task_validation  # noqa: F401
    from agent.model_selection import (
        _discover_available_local_runtimes,
        _effective_context_window,
        _make_selected_local_chat_model,
        inspect_openai_compatible_model_capabilities,
        request_limits_for_model,
        request_limits_for_provider,
        select_online_model,
    )  # noqa: F401
    from agent.tool_display import (
        _append_captured_images_from_tool_results,
        _display_tool_error,
        _display_tool_request,
        _display_tool_result,
        _local_image_input_error,
        _redact_sensitive_values,
        _redact_tool_arguments,
        _tool_log_redactions,
        _tool_result_is_error,
    )  # noqa: F401
    from code_tasks import (
        CodeTaskWorkspace,
        checkpoint_code_task,
        finalize_code_task,
        run_project_unit_tests,
    )  # noqa: F401
    from skills import load_skills_from_folder, match_skill_by_relevancy  # noqa: F401
    from tools import (
        AVAILABLE_TOOLS,
        LOCAL_ONLY_NETWORK_TOOL_NAMES,
        MCP_TOOL_NAMES,
        MCP_TOOL_SOURCES,
        MCP_TOOL_TRANSPORTS,
        NETWORK_TOOL_NAMES,
        approved_tool_invocation,
        clear_schema_reads,
        close_mcp_sandbox_dirs,
        close_outbound_http_clients,
        describe_tool_catalog,
        get_tool_context,
        has_internet_connection,
        load_configured_mcp_tools,
        mark_internet_unavailable,
        mark_network_unavailable,
        mark_offline,
        note_network_failure,
        ollama_client_kwargs,
        record_network_failure,
        record_request_error,
        record_request_failure,
        reset_internet_check_cache,
        reset_internet_check_for_turn,
        set_offline,
        set_tool_context,
    )  # noqa: F401
    from tools.media import approve_local_capture, clear_captured_images  # noqa: F401

dispatch_scroll_command = _LazyProxy(
    "agent.command_dispatch", "dispatch_scroll_command"
)
dispatch_session_command = _LazyProxy(
    "agent.command_dispatch", "dispatch_session_command"
)
handle_scroll_command = _LazyProxy("agent.command_dispatch", "handle_scroll_command")
handle_session_command = _LazyProxy("agent.command_dispatch", "handle_session_command")
_format_interactive_help = _LazyProxy("agent.interactive", "format_help")
include_file_context = _LazyProxy("agent.interactive", "include_file_context")
include_folder_context = _LazyProxy("agent.interactive", "include_folder_context")
load_custom_slash_commands = _LazyProxy(
    "agent.interactive", "load_custom_slash_commands"
)
prompt_user_input = _LazyProxy("agent.interactive", "prompt_user_input")
_record_code_task_validation = _LazyProxy(
    "agent.learning", "_record_code_task_validation"
)
_discover_available_local_runtimes = _LazyProxy(
    "agent.model_selection", "_discover_available_local_runtimes"
)
_effective_context_window = _LazyProxy(
    "agent.model_selection", "_effective_context_window"
)
_make_selected_local_chat_model = _LazyProxy(
    "agent.model_selection", "_make_selected_local_chat_model"
)
inspect_openai_compatible_model_capabilities = _LazyProxy(
    "agent.model_selection", "inspect_openai_compatible_model_capabilities"
)
request_limits_for_model = _LazyProxy(
    "agent.model_selection", "request_limits_for_model"
)
request_limits_for_provider = _LazyProxy(
    "agent.model_selection", "request_limits_for_provider"
)
select_online_model = _LazyProxy("agent.model_selection", "select_online_model")
_display_tool_error = _LazyProxy("agent.tool_display", "_display_tool_error")
_display_tool_request = _LazyProxy("agent.tool_display", "_display_tool_request")
_display_tool_result = _LazyProxy("agent.tool_display", "_display_tool_result")
_redact_sensitive_values = _LazyProxy("agent.tool_display", "_redact_sensitive_values")
_redact_tool_arguments = _LazyProxy("agent.tool_display", "_redact_tool_arguments")
_tool_log_redactions = _LazyProxy("agent.tool_display", "_tool_log_redactions")
_tool_result_is_error = _LazyProxy("agent.tool_display", "_tool_result_is_error")
if not TYPE_CHECKING:
    CodeTaskWorkspace = _LazyProxy("code_tasks", "CodeTaskWorkspace")
    checkpoint_code_task = _LazyProxy("code_tasks", "checkpoint_code_task")
    finalize_code_task = _LazyProxy("code_tasks", "finalize_code_task")
    run_project_unit_tests = _LazyProxy("code_tasks", "run_project_unit_tests")
    load_skills_from_folder = _LazyProxy("skills", "load_skills_from_folder")
    match_skill_by_relevancy = _LazyProxy("skills", "match_skill_by_relevancy")
    AVAILABLE_TOOLS = _LazyProxy("tools", "AVAILABLE_TOOLS")
    LOCAL_ONLY_NETWORK_TOOL_NAMES = _LazyProxy("tools", "LOCAL_ONLY_NETWORK_TOOL_NAMES")
    MCP_TOOL_NAMES = _LazyProxy("tools", "MCP_TOOL_NAMES")
    MCP_TOOL_SOURCES = _LazyProxy("tools", "MCP_TOOL_SOURCES")
    MCP_TOOL_TRANSPORTS = _LazyProxy("tools", "MCP_TOOL_TRANSPORTS")
    NETWORK_TOOL_NAMES = _LazyProxy("tools", "NETWORK_TOOL_NAMES")
    approved_tool_invocation = _LazyProxy("tools", "approved_tool_invocation")
clear_schema_reads = _LazyProxy("tools", "clear_schema_reads")
close_mcp_sandbox_dirs = _LazyProxy("tools", "close_mcp_sandbox_dirs")
close_outbound_http_clients = _LazyProxy("tools", "close_outbound_http_clients")
describe_tool_catalog = _LazyProxy("tools", "describe_tool_catalog")
get_tool_context = _LazyProxy("tools", "get_tool_context")
has_internet_connection = _LazyProxy("tools", "has_internet_connection")
load_configured_mcp_tools = _LazyProxy("tools", "load_configured_mcp_tools")
mark_internet_unavailable = _LazyProxy("tools", "mark_internet_unavailable")
mark_network_unavailable = _LazyProxy("tools", "mark_network_unavailable")
mark_offline = _LazyProxy("tools", "mark_offline")
note_network_failure = _LazyProxy("tools", "note_network_failure")
ollama_client_kwargs = _LazyProxy("tools", "ollama_client_kwargs")
record_network_failure = _LazyProxy("tools", "record_network_failure")
record_request_error = _LazyProxy("tools", "record_request_error")
record_request_failure = _LazyProxy("tools", "record_request_failure")
reset_internet_check_cache = _LazyProxy("tools", "reset_internet_check_cache")
reset_internet_check_for_turn = _LazyProxy("tools", "reset_internet_check_for_turn")
set_offline = _LazyProxy("tools", "set_offline")
set_tool_context = _LazyProxy("tools", "set_tool_context")

LOCAL_MEDIA_TOOL_NAMES = _LazyProxy("tools", "LOCAL_MEDIA_TOOL_NAMES")
_append_captured_images_from_tool_results = _LazyProxy(
    "agent.tool_display", "_append_captured_images_from_tool_results"
)
_local_image_input_error = _LazyProxy("agent.tool_display", "_local_image_input_error")
approve_local_capture = _LazyProxy("tools.media", "approve_local_capture")
clear_captured_images = _LazyProxy("tools.media", "clear_captured_images")
_run_memory_maintenance = _LazyProxy("agent.memory_context", "_run_memory_maintenance")
from .task_commands import _run_task_management
