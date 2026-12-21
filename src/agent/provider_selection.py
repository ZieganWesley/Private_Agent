from agent.lazy_imports import _LazyProxy

# ruff: noqa: F401, I001, E402
# F401 stays: this module re-exports names for the package facade.
import asyncio
import importlib.util
import logging
import re
from typing import Any, cast, TYPE_CHECKING
from ui.console import console_size as _console_size
from ui.startup import ready_header

from config import (
    APP_CONFIG,
    ENABLE_WEB_RESEARCH,
    MAX_HISTORY_MESSAGES,
    ONLINE_PERMISSION_OVERRIDE,
    OVERRIDE_TOOL_LIST,
    PREFERRED_MODEL,
    RAG_DOCS_DEFAULT,
    RAG_INDEX_PATH,
    WEB_RESEARCH_CONSENT,
)
from utils.run_logging import RUN_LOGGER, log_event

SandboxManager = _LazyProxy("sandbox", "SandboxManager")
from .console import console
from .lazy_imports import _LazyProxy
from .memory_context import (
    _build_startup_memory_context,
    initialize_knowledge_base,
    knowledge_base_signature,
)
from .providers.provider_fallback import (
    _bind_tools,
)
from .providers.provider_resume import (
    always_ask_provider,
    auto_select_single_provider,
    match_runtime_by_address,
    persist_provider_choice,
    provider_record_for_resume,
)
from .providers import (
    has_saved_online_config as _has_saved_online_config,
)
from .deferred_model import DeferredModel
from .session.session_state import SESSION_INFO as _SESSION_INFO


def _runtime_version() -> str:
    """Return the installed package version, or ``dev`` in a source checkout."""
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version("private-agent")
    except PackageNotFoundError:
        return "dev"


def _deferred_bind_tools(llm: Any, tools_list: list[Any]) -> Any:
    """Bind tools once a deferred model resolves, never before confirmation.

    A runtime's model may not expose ``bind_tools`` at all; that failure must
    not abort configuration, so the resolved model is used without tools.
    """
    if not isinstance(llm, DeferredModel):
        return _bind_tools(llm, tools_list)

    def _build() -> Any:
        resolved = llm.resolve()
        binder = getattr(resolved, "bind_tools", None)
        if binder is None:
            return resolved
        try:
            return binder(tools_list)
        except Exception:  # noqa: BLE001 - the model may reject tools
            return resolved

    return DeferredModel(_build)


from .session.session_types import ProviderPreference, ProviderSelection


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

from agent.command_dispatch import (
    dispatch_scroll_command,
    dispatch_session_command,
    handle_scroll_command,
    handle_session_command,
)
from agent.interactive import (
    format_help as _format_interactive_help,
    include_file_context,
    include_folder_context,
    load_custom_slash_commands,
    prompt_user_input,
)
from agent.learning import _record_code_task_validation
from agent.model_selection import (
    _discover_available_local_runtimes,
    _effective_context_window,
    _make_selected_local_chat_model,
    inspect_openai_compatible_model_capabilities,
    request_limits_for_model,
    request_limits_for_provider,
    select_online_model,
)
from agent.tool_display import (
    _display_tool_error,
    _display_tool_request,
    _display_tool_result,
    _redact_sensitive_values,
    _redact_tool_arguments,
    _tool_log_redactions,
    _tool_result_is_error,
)
from code_tasks import (
    CodeTaskWorkspace,
    checkpoint_code_task,
    finalize_code_task,
    run_project_unit_tests,
)
from skills import load_skills_from_folder, match_skill_by_relevancy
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
)

LOCAL_MEDIA_TOOL_NAMES = _LazyProxy("tools", "LOCAL_MEDIA_TOOL_NAMES")
_append_captured_images_from_tool_results = _LazyProxy(
    "agent.tool_display", "_append_captured_images_from_tool_results"
)
_local_image_input_error = _LazyProxy("agent.tool_display", "_local_image_input_error")
approve_local_capture = _LazyProxy("tools.media", "approve_local_capture")
clear_captured_images = _LazyProxy("tools.media", "clear_captured_images")


OS_ISOLATED_TOOL_NAMES = frozenset(
    {
        "run_shell_command",
        "run_project_unit_tests",
        "checkpoint_code_task",
        "finalize_code_task",
    }
)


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


def _runtime_tool_state() -> tuple[dict[str, Any], frozenset[str], bool]:
    """Read the tool registry through the runtime module.

    The runtime module is the compatibility surface that tests and callers
    patch; reading it here (instead of copying values into this module)
    keeps those overrides local to the test that sets them.
    """
    from . import runtime as runtime_module

    return (
        getattr(runtime_module, "AVAILABLE_TOOLS", {}),
        frozenset(getattr(runtime_module, "OVERRIDE_TOOL_LIST", frozenset())),
        bool(getattr(runtime_module, "ONLINE_PERMISSION_OVERRIDE", False)),
    )


def _device_tools_allowed(provider_type: str) -> bool:
    """Local-only (location/media) tools: Local provider, or the explicit override."""
    _, _, online_override = _runtime_tool_state()
    return provider_type == "local" or online_override


def _tool_unavailable_reason(
    name: str,
    *,
    provider_type: str,
    capabilities: dict,
    isolation_warning: str | None,
) -> str | None:
    if name in OS_ISOLATED_TOOL_NAMES and isolation_warning:
        return isolation_warning
    if name in NETWORK_TOOL_NAMES and (
        not ENABLE_WEB_RESEARCH or WEB_RESEARCH_CONSENT == "never"
    ):
        return "Online research is disabled by configuration."
    if name in LOCAL_ONLY_NETWORK_TOOL_NAMES and not _device_tools_allowed(
        provider_type
    ):
        return "Current-location lookup requires the Local provider."
    if name in LOCAL_MEDIA_TOOL_NAMES:
        if not _device_tools_allowed(provider_type):
            return "Local media tools require the Local provider."
        if (
            name
            in {
                "capture_webcam_image",
                "load_workspace_image",
                "load_workspace_video",
            }
            and capabilities.get("vision") is not True
        ):
            return "The selected local model does not declare vision support."
    return None


def _tools_for_model(
    *,
    provider_type: str,
    capabilities: dict,
    isolation_warning: str | None,
) -> list:
    available_tools, override_tool_list, _ = _runtime_tool_state()
    return [
        tool_object
        for name, tool_object in available_tools.items()
        if _tool_unavailable_reason(
            name,
            provider_type=provider_type,
            capabilities=capabilities,
            isolation_warning=isolation_warning,
        )
        is None
        or name in override_tool_list
    ]


_ACTIVE_RAG_TASK = None


async def _choose_provider(
    *,
    verbose_startup: bool,
    preference: ProviderPreference,
    memory,
    local_runtimes,
    isolation_warning,
    thinking_enabled,
    thinking_effort,
    permission_mode,
    loaded_skills,
    mode_label,
    is_rag_active,
    vectorstore,
    session_id,
    skills_folder_input,
    docs_input: str = "",
    non_interactive: bool = False,
    interactive: bool = True,
    input_provider=None,
    configuration=None,
) -> ProviderSelection | None:
    """Ask for a provider and model, initialise it and print the ready summary."""
    global _ACTIVE_RAG_TASK
    from . import runtime as _rt

    if configuration is not None:
        from ui.config_flow import ConfigStep

        configuration.enter_step(
            ConfigStep.PROVIDER_MODEL,
            "Choose the runtime provider and target model.",
        )
    _input = input_provider if input_provider is not None else console.input
    rag_state = None
    available_models: list = []
    console.print("\n[bold underline]Model Provider[/bold underline]")
    from providers.selection import (
        load_last_provider,
        match_runtime,
        optional_dependency_hint,
        pick_default_model,
        requested_model,
        requested_provider,
    )

    last_used = (await asyncio.to_thread(load_last_provider)) or {}
    resumed_runtime = None
    resumed_record = await asyncio.to_thread(
        provider_record_for_resume, memory, session_id
    )
    if resumed_record:
        resumed_runtime = match_runtime(
            resumed_record.display_name, local_runtimes
        ) or match_runtime_by_address(resumed_record.base_url, local_runtimes)
    online_options: list[tuple[int, str, bool]] = []
    next_choice = len(local_runtimes) + 1
    if preference.online_preference is not None:
        label = (
            "Online — configured in config (session preference)"
            if preference.online_preference
            else "Online — manual details (session preference)"
        )
        online_options.append((next_choice, label, preference.online_preference))
    elif _has_saved_online_config(_rt.APP_CONFIG):
        online_options.extend(
            [
                (
                    next_choice,
                    "Online — configured in config",
                    True,
                ),
                (
                    next_choice + 1,
                    "Online — enter details manually",
                    False,
                ),
            ]
        )
    else:
        online_options.append(
            (
                next_choice,
                "Online — enter details manually",
                False,
            )
        )
    if preference.online_preference is not None or _has_saved_online_config(
        _rt.APP_CONFIG
    ):
        default_choice = str(online_options[0][0])
    else:
        default_choice = "1" if local_runtimes else str(online_options[0][0])
    for _index, _runtime in enumerate(local_runtimes, 1):
        if last_used.get("display_name") == _runtime.name:
            default_choice = str(_index)
            break
    last_choice = online_options[-1][0]
    _arrow_choices: list[tuple[str, str]] = (
        [
            (
                str(_i),
                f"Local ({_rt.name}) — {len(_rt.models)} model(s)"
                + (" (last used)" if last_used.get("display_name") == _rt.name else ""),
            )
            for _i, _rt in enumerate(local_runtimes, 1)
        ]
        + [(str(_cn), _label) for _cn, _label, _ in online_options]
        + [("0", "Exit")]
    )
    flagged_provider = requested_provider()
    flagged_runtime = match_runtime(flagged_provider, local_runtimes)
    if flagged_provider and flagged_runtime is None:
        console.print(
            f"[warning][Provider flag][/warning] '{flagged_provider}' is not "
            "reachable; choose from the list below."
        )
    preselected_model: str | None = None
    if flagged_runtime is not None:
        provider_choice: str | None = str(local_runtimes.index(flagged_runtime) + 1)
        console.print(
            f"[success][Provider flag][/success] Using {flagged_runtime.name} "
            "(from --provider)."
        )
    elif resumed_runtime is not None:
        provider_choice = str(local_runtimes.index(resumed_runtime) + 1)
        resumed_models = list(resumed_runtime.models)
        if resumed_record.model in resumed_models:
            preselected_model = resumed_record.model
            console.print(
                f"[success][Resume][/success] Continuing with {resumed_runtime.name} "
                f"· {resumed_record.model} (recorded provider)."
            )
        elif resumed_models:
            console.print(
                f"[warning][Resume][/warning] {resumed_runtime.name} no longer has "
                f"'{resumed_record.model}'; choosing the closest available model."
            )
        else:
            console.print(
                f"[warning][Resume][/warning] {resumed_runtime.name} is running but "
                "advertises no chat models."
            )
    elif (
        len(local_runtimes) == 1
        and not always_ask_provider(_rt.APP_CONFIG)
        and auto_select_single_provider(_rt.APP_CONFIG)
    ):
        provider_choice = "1"
        console.print(
            f"[success][Local runtime][/success] Using {local_runtimes[0].name} (only reachable local provider)."
        )
    else:
        from ui.menu import select_menu

        provider_choice = select_menu(
            "Choose provider",
            [(value, label) for value, label in _arrow_choices],
            console=console,
            input_fn=_input,
            default=default_choice,
            prompt="Choose provider",
            allow_cancel=True,
        )
        if provider_choice is None:
            # Cancelling the picker must exit, not fall back to the default
            # provider and continue the configuration flow.
            preference.exit_requested = True
            return None
        provider_choice = str(provider_choice)
    assert provider_choice is not None
    if provider_choice == "0":
        preference.exit_requested = True
        return None
    selected_online_option = next(
        (option for option in online_options if provider_choice == str(option[0])),
        None,
    )
    if selected_online_option is not None:
        selected_local_runtime = None
        selected_online_preference = selected_online_option[2]
        if preference.online_selection is None:
            preference.online_selection = _rt.select_online_model(
                selected_online_preference
            )
        if preference.online_selection is None:
            return None
        preference.online_preference = selected_online_preference
        provider_type = "online"
        selected_model = preference.online_selection["model_name"]
        capabilities = preference.online_selection["capabilities"]
        llm = preference.online_selection["model"]
        tools_list = (
            _tools_for_model(
                provider_type=provider_type,
                capabilities=capabilities,
                isolation_warning=isolation_warning,
            )
            if preference.online_selection["allow_tools"]
            else []
        )
        if (
            not preference.online_selection["share_context"]
            and not ONLINE_PERMISSION_OVERRIDE
        ):
            tools_list = [
                tool
                for tool in tools_list
                if tool.name
                not in {
                    "create_task_plan",
                    "inspect_task_plan",
                    "update_todo_step",
                    "revise_task_plan",
                }
            ]
        if preference.online_selection["allow_tools"]:
            try:
                llm_with_tools = _bind_tools(llm, tools_list)
            except Exception as exc:  # noqa: BLE001 - bind_tools errors depend on the endpoint; continue without tools
                console.print(
                    f"[warning]The selected endpoint/model does not accept tool calls "
                    f"({type(exc).__name__}); continuing without tools.[/warning]"
                )
                llm_with_tools = llm
                capabilities["tools"] = False
                preference.online_selection["allow_tools"] = False
        else:
            llm_with_tools = llm
        log_event(
            RUN_LOGGER,
            "providers.online_model_selected",
            model=selected_model,
            base_url=preference.online_selection["base_url"],
            tools_enabled=bool(preference.online_selection["allow_tools"]),
        )
        if verbose_startup:
            console.print(
                f"[success][Online model][/success] {selected_model} at "
                f"{preference.online_selection['base_url']}"
            )
    elif provider_choice.isdigit() and 1 <= int(provider_choice) <= len(local_runtimes):
        local_runtime = local_runtimes[int(provider_choice) - 1]
        selected_local_runtime = local_runtime
        provider_type = "local"
        available_models = list(local_runtime.models)
        if _rt.PREFERRED_MODEL in available_models:
            available_models.remove(_rt.PREFERRED_MODEL)
            available_models.insert(0, _rt.PREFERRED_MODEL)
        model_preference = requested_model() or preselected_model or ""
        flagged_model = pick_default_model(available_models, model_preference)
        if model_preference and flagged_model in available_models:
            available_models.remove(flagged_model)
            available_models.insert(0, flagged_model)
        if not available_models:
            console.print(
                f"[warning]{local_runtime.name} is running, but it advertises "
                "no chat models. Choose another runtime or online mode.[/warning]"
            )
            return None
        _embedding_models = tuple(getattr(local_runtime, "embedding_models", ()) or ())
        _reranker_models = tuple(getattr(local_runtime, "reranker_models", ()) or ())
        if _embedding_models or _reranker_models:
            console.print(
                f"[info][Model roles][/info] {local_runtime.name}: "
                f"{len(available_models)} chat, "
                f"{len(_embedding_models)} embedding, "
                f"{len(_reranker_models)} reranker"
            )
            if _embedding_models:
                console.print(
                    "  embedding: " + ", ".join(str(m) for m in _embedding_models)
                )
            if _reranker_models:
                console.print(
                    "  reranker: " + ", ".join(str(m) for m in _reranker_models)
                )
        if _rt.PREFERRED_MODEL and _rt.PREFERRED_MODEL not in available_models:
            console.print(
                f"[warning]Configured preferred model '{_rt.PREFERRED_MODEL}' is not "
                f"installed in {local_runtime.name}.[/warning]"
            )
        requested_exact = next(
            (
                model_name
                for model_name in available_models
                if model_name.strip().lower() == requested_model().lower()
            ),
            None,
        )
        if requested_exact is not None:
            preselected_model = requested_exact
        if preselected_model is not None:
            selected_model = preselected_model
            console.print(f"[success][Model][/success] Using {preselected_model}.")
        else:
            from ui.menu import select_menu

            _model_choice = select_menu(
                f"Select model · {local_runtime.name}",
                [
                    (
                        str(model_index),
                        model_name
                        + (
                            " (configured, preferred)"
                            if _rt.PREFERRED_MODEL and model_name == _rt.PREFERRED_MODEL
                            else ""
                        ),
                    )
                    for model_index, model_name in enumerate(available_models, 1)
                ],
                console=console,
                input_fn=_input,
                default="1",
                prompt="Select model choice",
            )
            if _model_choice is None:
                # Cancelling the model picker aborts configuration; choosing
                # the first model would silently start an unintended provider.
                console.print("[warning][Model][/warning] Model selection cancelled.")
                return None
            try:
                selected_model = available_models[int(_model_choice or "") - 1]
            except TypeError, ValueError, IndexError:
                selected_model = available_models[0]
        capabilities = await asyncio.to_thread(
            _rt.inspect_openai_compatible_model_capabilities,
            local_runtime,
            selected_model,
        )
        if capabilities["tools"] is False:
            tool_capable_model = None
            for candidate in available_models:
                if candidate == selected_model:
                    continue
                candidate_capabilities = await asyncio.to_thread(
                    _rt.inspect_openai_compatible_model_capabilities,
                    local_runtime,
                    candidate,
                )
                if candidate_capabilities["tools"] is True:
                    tool_capable_model = candidate
                    break
            if tool_capable_model:
                console.print(
                    f"[warning][Capability routing] {selected_model} does not support tools; "
                    f"using compatible local model {tool_capable_model} for agent tasks.[/warning]"
                )
                log_event(
                    RUN_LOGGER,
                    "providers.model_routed_for_tools",
                    original_model=selected_model,
                    routed_model=tool_capable_model,
                )
                selected_model = tool_capable_model
                capabilities = await asyncio.to_thread(
                    _rt.inspect_openai_compatible_model_capabilities,
                    local_runtime,
                    selected_model,
                )

        # Keep the summary usable before confirmation: remember the
        # constructor instead of building the provider client now.  The
        # confirmation gate resolves it only when the user chooses to enter
        # the chat rather than reconfigure.
        def _build_local_model(
            runtime: Any = local_runtime,
            model: str = selected_model,
            caps: dict[str, Any] = capabilities,
        ) -> Any:
            # Log (and build) the client only when the deferred model is
            # actually resolved, i.e. after the confirmation gate, so the
            # configuration page never prints a model-init line.
            console.print(
                f"[success][Info] Initializing local model client for: {model}[/success]"
            )
            return _make_selected_local_chat_model(
                runtime,
                model,
                thinking_enabled=thinking_enabled,
                thinking_effort=thinking_effort,
                capabilities=caps,
            )

        llm = DeferredModel(_build_local_model)
        tools_list = _tools_for_model(
            provider_type=provider_type,
            capabilities=capabilities,
            isolation_warning=isolation_warning,
        )
        if capabilities["tools"] is False:
            llm_with_tools = llm
        else:
            try:
                llm_with_tools = _deferred_bind_tools(llm, tools_list)
            except Exception as exc:  # noqa: BLE001 - bind_tools errors depend on the runtime; continue without tools
                fallback_model = None
                for candidate in available_models:
                    if candidate == selected_model:
                        continue
                    candidate_capabilities = await asyncio.to_thread(
                        _rt.inspect_openai_compatible_model_capabilities,
                        local_runtime,
                        candidate,
                    )
                    if candidate_capabilities["tools"] is True:
                        fallback_model = candidate
                        break
                if fallback_model is None:
                    console.print(
                        f"[warning][Model limitation] Tool binding failed for {selected_model} "
                        f"({type(exc).__name__}); continuing without tools.[/warning]"
                    )
                    llm_with_tools = llm
                else:
                    console.print(
                        f"[warning][Model fallback] Switching to tool-capable model {fallback_model}.[/warning]"
                    )
                    selected_model = fallback_model
                    capabilities = await asyncio.to_thread(
                        _rt.inspect_openai_compatible_model_capabilities,
                        local_runtime,
                        selected_model,
                    )

                    def _build_fallback_model(
                        runtime: Any = local_runtime,
                        model: str = selected_model,
                        caps: dict[str, Any] = capabilities,
                    ) -> Any:
                        console.print(
                            f"[success][Info] Initializing local model client for: {model}[/success]"
                        )
                        return _make_selected_local_chat_model(
                            runtime,
                            model,
                            thinking_enabled=thinking_enabled,
                            thinking_effort=thinking_effort,
                            capabilities=caps,
                        )

                    llm = DeferredModel(_build_fallback_model)
                    llm_with_tools = _deferred_bind_tools(llm, tools_list)
        log_event(
            RUN_LOGGER,
            "providers.local_runtime_selected",
            runtime=local_runtime.name,
            runtime_kind=local_runtime.kind,
            model=selected_model,
        )
        await asyncio.to_thread(
            persist_provider_choice,
            console=console,
            memory=memory,
            session_id=session_id,
            runtime=local_runtime,
            model=selected_model,
            capabilities=capabilities,
            previous=resumed_record,
        )
    else:
        console.print(
            f"[error]Choose a provider number between 1 and {last_choice}.[/error]"
        )
        return None
    if provider_type == "online" and docs_input:
        from rag.rag_startup import finalize_online_rag

        online_rag = await finalize_online_rag(
            docs_input=docs_input,
            local_runtimes=local_runtimes,
            online_selection=preference.online_selection,
            console=console,
            interactive=interactive,
            input_fn=_input,
            loaded_skills=loaded_skills,
            rag_index_path=RAG_INDEX_PATH,
            app_config=_rt.APP_CONFIG,
            initialize_knowledge_base_fn=_rt.initialize_knowledge_base,
            knowledge_base_signature_fn=_rt.knowledge_base_signature,
            previous_task=_ACTIVE_RAG_TASK,
        )
        if online_rag is not None:
            rag_state, mode_label = online_rag
            vectorstore, is_rag_active, rag_signature, rag_last_check, rag_task = (
                rag_state
            )
            _ACTIVE_RAG_TASK = None
    if provider_type == "local":
        webcam_status = (
            "webcam, workspace image, and sampled workspace video input enabled"
            if capabilities["vision"] is True
            else (
                "webcam, workspace image, and workspace video input unavailable "
                "(model lacks vision support)"
            )
        )
        missing_media = [
            package
            for package, module in (
                ("opencv-python-headless", "cv2"),
                ("Pillow", "PIL"),
                ("sounddevice", "sounddevice"),
                ("faster-whisper", "faster_whisper"),
            )
            if importlib.util.find_spec(module) is None
        ]
        if missing_media:
            console.print(
                "[warning][Local media][/warning] "
                f"{webcam_status}; optional media packages missing "
                f"({', '.join(missing_media)}); install with "
                '`pip install ".[media]"`. Workspace PCM WAV transcription '
                "is local-only and requires per-use approval."
            )
        elif capabilities["vision"] is not True:
            console.print(f"[warning][Local media][/warning] {webcam_status}.")
    console.print(
        "[info][Capabilities][/info] "
        + ", ".join(
            f"{name}={'yes' if value else 'no' if value is False else 'unknown'}"
            for name, value in capabilities.items()
            if name != "context_window"
        )
    )
    include_private_context = (
        provider_type == "local"
        or cast("dict[str, Any]", preference.online_selection)["share_context"]
    )
    startup_memory_context = (
        await asyncio.to_thread(
            _build_startup_memory_context,
            memory,
            skills_folder_input or None,
            exclude_session_id=session_id,
            session_id=session_id,
        )
        if include_private_context
        else ""
    )
    chat_history = (
        await asyncio.to_thread(
            memory.load_history, session_id, limit=MAX_HISTORY_MESSAGES
        )
        if include_private_context
        else []
    )
    context_summary = ""
    session_summary_saved = await asyncio.to_thread(
        memory.ends_with_summary, session_id
    )
    _SESSION_INFO.update(
        {
            "SQL session ID": session_id,
            "Session mode": re.sub(r"\[/?[^\]]*\]", "", mode_label),
            "Agent (permission) mode": permission_mode,
            "Model provider": (
                f"Local ({selected_local_runtime.name})"
                if provider_type == "local" and selected_local_runtime
                else "Online"
            ),
            "Model": selected_model,
            "Thinking": (
                f"{'on' if thinking_enabled else 'off'} (effort: {thinking_effort})"
            ),
            "Workspace": str(SandboxManager.get_root()),
            "Local RAG": (
                f"on ({docs_input})"
                if is_rag_active and docs_input
                else ("inactive" if docs_input else "off")
            ),
            "Skills loaded": len(loaded_skills),
            "Resumed history messages": len(chat_history),
        }
    )
    from ui.chat_screen import terminal_capable

    if non_interactive or not terminal_capable():
        console.print(
            ready_header(
                model=selected_model,
                provider=(
                    f"Local ({selected_local_runtime.name})"
                    if provider_type == "local" and selected_local_runtime
                    else "Online"
                ),
                permission=permission_mode.title(),
                isolation=(
                    f"Disabled — {isolation_warning}"
                    if isolation_warning
                    else "Available — bubblewrap + prlimit"
                ),
                workspace=SandboxManager.get_root(),
                rag=docs_input or RAG_DOCS_DEFAULT or "disabled",
                rag_active=is_rag_active,
                skills=len(loaded_skills),
                capabilities=capabilities,
                width=_console_size(console)[0],
            )
        )
        console.print(
            f"[dim]Version: {_runtime_version()} "
            f"· Workspace: {SandboxManager.get_root()} · Type /help for commands.[/dim]"
        )
    if configuration is not None:
        from ui.config_flow import ConfigStep

        configuration.complete_step(ConfigStep.PROVIDER_MODEL)
    return ProviderSelection(
        provider_type=provider_type,
        selected_model=selected_model,
        capabilities=capabilities,
        llm=llm,
        llm_with_tools=llm_with_tools,
        tools_list=tools_list,
        selected_local_runtime=selected_local_runtime,
        include_private_context=include_private_context,
        startup_memory_context=startup_memory_context,
        chat_history=chat_history,
        context_summary=context_summary,
        session_summary_saved=session_summary_saved,
        available_models=available_models,
        rag_state=rag_state,
    )
