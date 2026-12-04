"""Session orchestration extracted from the runtime loop.

These helpers keep provider confirmation, RAG finalization and the live chat
surface out of ``_run_agent_cli_session`` without growing the runtime module.
"""

from __future__ import annotations

from typing import Any

from config import STATUS_BAR, WEB_RESEARCH_CONSENT

from .session_state import SESSION_INFO


def start_chat_surface(
    *,
    setup: Any,
    selection: Any,
    console: Any,
    model: str,
    permission: str,
    provider: str,
    thinking_enabled: bool,
    thinking_effort: str,
    skills: dict,
    capabilities: dict,
    rag_active: bool,
    input_history: Any,
    non_interactive: bool,
    llm: Any,
    show_welcome: bool,
) -> tuple[Any, Any]:
    """Build the presentation and start the persistent chat surface."""
    from agent.interactive import (
        SESSION_COMMANDS,
        SLASH_COMMANDS,
        load_custom_slash_commands,
    )
    from sandbox import SandboxManager
    from ui.completion import CommandCompleter
    from ui.session_presentation import SessionPresentation
    from ui.session_ui import start_session_surface

    workspace_root = str(SandboxManager.get_root())

    if llm is not None:
        from agent.subagent_runner import make_subagent_runner
        from tools import get_tool_context, set_tool_context

        context = get_tool_context()
        context.subagent_runner = make_subagent_runner(llm)
        set_tool_context(context)

    presentation = SessionPresentation.for_runtime(
        setup,
        selection,
        workspace_fallback=str(workspace_root),
        rag_active=rag_active,
    )
    # Both input surfaces complete from one catalogue: the slash commands the
    # session loop dispatches (including workspace Markdown commands), their
    # arguments, the loaded skills and @file references.
    # Online providers that do not expose thinking/reasoning support keep the
    # thinking slash commands visible but struck through so users know the
    # capability exists but is disabled for the selected endpoint.
    disabled_commands: set[str] = set()
    try:
        import agent.runtime as _runtime_mod

        if _runtime_mod._thinking_commands_disabled_for(capabilities):
            disabled_commands.update(
                {"/thinking", "/think", "/effort", "/think-status"}
            )
    except Exception:  # noqa: BLE001 - capability lookup is best effort
        if not bool((capabilities or {}).get("thinking")):
            disabled_commands.update(
                {"/thinking", "/think", "/effort", "/think-status"}
            )
    try:
        from agent.commands import registry as _registry

        _registry.set_disabled_commands(disabled_commands)
    except Exception:  # noqa: BLE001 - best effort global disabled set
        import logging

        from utils.run_logging import RUN_LOGGER, log_event

        log_event(
            RUN_LOGGER,
            "disabled_commands_set_failed",
            level=logging.DEBUG,
            exc_info=True,
        )
    completer = CommandCompleter(
        workspace_root,
        commands=SLASH_COMMANDS,
        session_commands=SESSION_COMMANDS,
        custom_commands=load_custom_slash_commands(workspace_root),
        skills=skills,
        disabled_commands=disabled_commands,
    )
    return start_session_surface(
        console=console,
        status_bar=STATUS_BAR,
        model=model,
        permission=permission,
        provider=provider,
        thinking_enabled=thinking_enabled,
        thinking_effort=thinking_effort,
        skills_count=len(skills),
        capabilities=capabilities,
        rag_enabled=rag_active,
        internet_online=True,
        internet_allowed=WEB_RESEARCH_CONSENT != "never",
        workspace_root=workspace_root,
        skills=skills,
        input_history=input_history,
        non_interactive=non_interactive,
        show_welcome=show_welcome,
        banner=presentation.ready_header(width=console.size.width),
        completer=completer,
    )


async def finalize_selected_rag(
    *,
    selection: Any,
    rag_task: Any,
    docs_input: str,
    vectorstore: Any,
    is_rag_active: bool,
    rag_signature: Any,
    rag_last_check: float,
) -> tuple[Any, bool, Any, float, Any]:
    """Apply the provider's RAG selection."""
    from rag.indexing import knowledge_base_signature
    from rag.rag_runtime import finalize_rag_selection
    from ui.console import console

    from .. import runtime as runtime_module

    result = await finalize_rag_selection(
        selection,
        rag_task,
        docs_input,
        console,
        SESSION_INFO,
        knowledge_base_signature,
        vectorstore,
        is_rag_active,
        rag_signature,
        rag_last_check,
    )
    previous_task = getattr(runtime_module, "_ACTIVE_RAG_TASK", None)
    if (
        previous_task is not None
        and previous_task is not rag_task
        and not getattr(previous_task, "done", lambda: True)()
    ):
        previous_task.cancel()
        import asyncio

        await asyncio.gather(previous_task, return_exceptions=True)
    runtime_module._ACTIVE_RAG_TASK = None
    return result


async def confirm_provider_selection(
    *,
    configuration: Any,
    selection: Any,
    permission_mode: str,
    rag_path: str,
    rag_active: bool,
    session_id: str,
    input_provider: Any,
) -> tuple[str, str, str, dict, Any, Any, list] | None:
    """Run the configuration gate, or discard startup when it asks to reconfigure."""
    from sandbox import SandboxManager
    from ui.config_flow import provider_label_for, run_configuration_gate
    from ui.console import console

    from ..runtime import _discard_session_startup

    try:
        from rag.rag_routes import remembered_embedding_route, remembered_rerank_route

        _embedding_route = remembered_embedding_route()
        _reranker_route = remembered_rerank_route()
    except Exception:  # noqa: BLE001 - optional RAG route inspection
        _embedding_route = None
        _reranker_route = None

    capabilities = getattr(selection, "capabilities", {}) or {}
    context_limit = (
        capabilities.get("context_window") if isinstance(capabilities, dict) else None
    )

    action = run_configuration_gate(
        console,
        configuration,
        provider=provider_label_for(selection),
        model=selection.selected_model,
        permission=permission_mode,
        workspace=str(SandboxManager.get_root()),
        rag_path=rag_path,
        rag_active=rag_active,
        session_id=session_id,
        capabilities=capabilities,
        context_limit=context_limit,
        embedding=_embedding_route,
        embedding_active=rag_active,
        reranker=_reranker_route,
        reranker_active=rag_active,
        input_fn=input_provider,
    )
    if action == "reconfigure":
        await _discard_session_startup()
        return None
    return (
        provider_label_for(selection),
        selection.provider_type,
        selection.selected_model,
        selection.capabilities,
        selection.llm,
        selection.llm_with_tools,
        selection.tools_list,
    )


__all__ = [
    "confirm_provider_selection",
    "finalize_selected_rag",
    "start_chat_surface",
]
