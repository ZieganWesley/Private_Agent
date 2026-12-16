"""Select-provider phase for an interactive agent CLI session (Step 14)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any


@dataclass
class SelectedProvider:
    """Result of a successful select-provider phase."""

    selection: Any
    provider_label: str
    provider_type: str
    selected_model: str
    capabilities: dict[str, Any]
    llm: Any
    llm_with_tools: Any
    tools_list: list[Any]
    selected_local_runtime: Any
    include_private_context: bool
    startup_memory_context: str
    chat_history: list[Any]
    context_summary: str
    session_summary_saved: bool
    available_models: list[Any]
    vectorstore: Any
    is_rag_active: bool
    rag_signature: Any
    rag_last_check: float
    rag_task: Any
    setup: Any = None


async def select_provider(
    *,
    verbose_startup: bool,
    preference: Any,
    memory: Any,
    local_runtimes: list[Any],
    isolation_warning: str | None,
    thinking_enabled: bool,
    thinking_effort: str,
    permission_mode: str,
    loaded_skills: dict[str, Any],
    mode_label: str,
    is_rag_active: bool,
    vectorstore: Any,
    rag_signature: Any,
    rag_last_check: float,
    rag_task: Any,
    session_id: str,
    skills_folder_input: str,
    docs_input: str,
    non_interactive: bool,
    interactive: bool,
    input_provider: Any,
    setup: Any,
) -> SelectedProvider | None | str:
    """Run the select-provider phase.

    Returns ``None`` on exit, the string ``"reconfigure"`` when the
    configuration gate asked to reconfigure, or a :class:`SelectedProvider`
    on success.
    """
    from .. import provider_selection as _ps
    from .. import runtime as _rt

    # Resolve the chooser, honouring either monkeypatch target.
    from ..turn_executor import _DEFAULT_CHOOSE_PROVIDER

    runtime_chooser = getattr(_rt, "_choose_provider", None)
    selection_chooser = getattr(_ps, "_choose_provider", None)
    if runtime_chooser is not None and runtime_chooser is not _DEFAULT_CHOOSE_PROVIDER:
        choose_provider = runtime_chooser
    elif selection_chooser is not None:
        choose_provider = selection_chooser
    else:
        choose_provider = _DEFAULT_CHOOSE_PROVIDER

    selection = await choose_provider(
        verbose_startup=verbose_startup,
        preference=preference,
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
        return None

    preselected_routes = None
    if getattr(setup, "rag_pending", False) and docs_input:
        try:
            from providers.endpoints import EndpointRegistry
            from rag.rag_routes import preselect_multiple_rag_routes
            from ui.console import console as _ui_console

            preselected_routes = await asyncio.to_thread(
                preselect_multiple_rag_routes,
                runtimes=local_runtimes,
                registry=EndpointRegistry.from_config(_rt.APP_CONFIG),
                console=_ui_console,
                interactive=interactive,
                embedding_enabled=str(getattr(_rt, "EMBEDDING_PROVIDER", ""))
                .strip()
                .lower()
                != "none",
            )
        except Exception:  # noqa: BLE001 - fall back to post-confirm route resolution
            preselected_routes = None

    # Ask for the enter/reconfigure decision before starting RAG models or
    # resolving the deferred provider client.  A reconfigure pass must not
    # download or initialize anything.
    confirmed = await _rt._confirm_provider_selection(
        configuration=setup.configuration,
        selection=selection,
        permission_mode=permission_mode,
        rag_path=docs_input,
        rag_active=is_rag_active,
        session_id=session_id,
        input_provider=input_provider,
        rag_pending=bool(getattr(setup, "rag_pending", False)),
    )
    if confirmed is None:
        return "reconfigure"

    if getattr(setup, "rag_pending", False):
        # The configuration page deferred all RAG work; load the knowledge
        # base only now that the user confirmed entering the chat.
        (
            vectorstore,
            is_rag_active,
            rag_signature,
            rag_task,
            rag_last_check,
        ) = await _rt._initialize_confirmed_rag(
            docs_input=docs_input,
            local_runtimes=local_runtimes,
            interactive=interactive,
            input_fn=input_provider,
            rag_index_path=_rt.RAG_INDEX_PATH,
            app_config=_rt.APP_CONFIG,
            preselected_routes=preselected_routes,
        )
        from dataclasses import replace

        if is_rag_active:
            mode_label = (
                "[info]Skilled Private Agent[/info]"
                if loaded_skills
                else "[info]Private Agent[/info]"
            )
        setup = replace(
            setup,
            vectorstore=vectorstore,
            is_rag_active=is_rag_active,
            rag_signature=rag_signature,
            rag_last_check=rag_last_check,
            rag_task=rag_task,
            rag_pending=False,
            rag_detail="" if is_rag_active else "index unavailable",
            mode_label=mode_label,
        )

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

    (
        provider_label,
        provider_type,
        selected_model,
        capabilities,
        llm,
        llm_with_tools,
        tools_list,
    ) = confirmed

    # Everything the configuration stage printed (the gate's summary and any
    # deferred RAG/model startup logs) belongs to the configuration screen;
    # clear it only now, right before the chat surface starts, so the last
    # stage's output never bleeds onto the chat page.
    from ui.config_flow import finish_configuration_screen

    finish_configuration_screen(getattr(setup, "configuration", None))

    return SelectedProvider(
        selection=selection,
        provider_label=provider_label,
        provider_type=provider_type,
        selected_model=selected_model,
        capabilities=capabilities,
        llm=llm,
        llm_with_tools=llm_with_tools,
        tools_list=tools_list,
        selected_local_runtime=selection.selected_local_runtime,
        include_private_context=selection.include_private_context,
        startup_memory_context=selection.startup_memory_context,
        chat_history=selection.chat_history,
        context_summary=selection.context_summary,
        session_summary_saved=selection.session_summary_saved,
        available_models=selection.available_models,
        vectorstore=vectorstore,
        is_rag_active=is_rag_active,
        rag_signature=rag_signature,
        rag_last_check=rag_last_check,
        rag_task=rag_task,
        setup=setup,
    )
