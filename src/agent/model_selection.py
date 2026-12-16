# ruff: noqa: F401, E402
# F401 stays: this module re-exports names for the package facade.
"""Chat-model construction, capability inspection and online model picking."""

from __future__ import annotations

import importlib

from agent.lazy_imports import _LazyProxy

try:
    ollama: Any = importlib.import_module("ollama")
except Exception:  # noqa: BLE001 - optional dependency
    ollama = None

import contextlib
import sys
from collections.abc import Sequence
from getpass import getpass
from typing import TYPE_CHECKING, Any

from config import (
    APP_CONFIG,
    HARDWARE_ACCELERATION_MODE,
    INTERNET_CHECK_TIMEOUT,
    MAX_CONTEXT_TOKENS,
    MAX_MODEL_CAPABILITY_CACHE_ENTRIES,
    MAX_OUTPUT_TOKENS,
    MAX_TOOL_CALLS,
    MAX_TOOL_ITERATIONS,
    MODEL_TEMPERATURE,
    OLLAMA_BASE_URL,
    ONLINE_MAX_RETRIES,
    ONLINE_MODEL_LIST_LIMIT,
    ONLINE_MODEL_LIST_TIMEOUT,
    ONLINE_PERMISSION_OVERRIDE,
    ONLINE_REQUEST_TIMEOUT,
    PROVIDER_API_MODE,
)

ollama_acceleration_options = _LazyProxy("hardware", "ollama_acceleration_options")
EndpointRegistry = _LazyProxy("providers.endpoints", "EndpointRegistry")
is_loopback_url = _LazyProxy("providers.endpoints", "is_loopback_url")
remote_allowed = _LazyProxy("providers.endpoints", "remote_allowed")
TransportChatModel = _LazyProxy("providers.transport_model", "TransportChatModel")

console = _LazyProxy("agent.console", "console")
if TYPE_CHECKING:
    from agent.local_runtimes import LocalRuntime
    from agent.model_catalog import (
        DEFAULT_CATALOG_TTL_SECONDS,
        ModelCatalog,
        ModelRecord,
        RequestLimits,
    )
else:
    LocalRuntime = _LazyProxy("agent.local_runtimes", "LocalRuntime")
    DEFAULT_CATALOG_TTL_SECONDS = _LazyProxy(
        "agent.model_catalog", "DEFAULT_CATALOG_TTL_SECONDS"
    )
    ModelCatalog = _LazyProxy("agent.model_catalog", "ModelCatalog")
    ModelRecord = _LazyProxy("agent.model_catalog", "ModelRecord")
    RequestLimits = _LazyProxy("agent.model_catalog", "RequestLimits")

_is_loopback_url = _LazyProxy("agent.local_runtimes", "_is_loopback_url")
discover_local_runtimes = _LazyProxy("agent.local_runtimes", "discover_local_runtimes")
detect_openai_compatible_capabilities = _LazyProxy(
    "agent.model_capabilities", "detect_openai_compatible_capabilities"
)
detect_openai_compatible_model_record = _LazyProxy(
    "agent.model_capabilities", "detect_openai_compatible_model_record"
)
_create_openai_compatible_chat_model = _LazyProxy(
    "agent.providers", "create_openai_compatible_chat_model"
)
_create_robust_local_chat_model = _LazyProxy(
    "agent.providers", "create_robust_local_chat_model"
)
_select_online_model = _LazyProxy("agent.providers", "select_online_model")
_validate_online_base_url = _LazyProxy("agent.providers", "validate_online_base_url")
_SESSION_STATS = _LazyProxy("agent.session.session_state", "SESSION_STATS")


def _configured_probe_ttl() -> float:
    models = APP_CONFIG.get("models", {}) if isinstance(APP_CONFIG, dict) else {}
    raw = models.get("endpoint_probe_ttl_seconds") if isinstance(models, dict) else None
    if isinstance(raw, (int, float)) and not isinstance(raw, bool) and raw > 0:
        return float(raw)
    return DEFAULT_CATALOG_TTL_SECONDS


_MODEL_CAPABILITIES_CACHE: dict[tuple[str, ...], dict[str, bool | None | int]] = {}
_MODEL_CATALOG = ModelCatalog(
    ttl_seconds=_configured_probe_ttl(),
    max_entries=MAX_MODEL_CAPABILITY_CACHE_ENTRIES,
)
_MODEL_CONSTRUCTION_COUNT: int = 0


def model_construction_count() -> int:
    """Return how many chat-model objects this process has constructed."""
    return _MODEL_CONSTRUCTION_COUNT


def _ollama_client(*args, **kwargs):
    """Lazily import and build an Ollama client (keeps ollama optional)."""
    try:
        import ollama as _ollama
    except ImportError:
        from ui.console import console
        from utils.optional_dependencies import handle_missing_library

        if not handle_missing_library(
            "ollama", console=console, command="Ollama provider"
        ):
            raise
        import ollama as _ollama
    return _ollama.Client(*args, **kwargs)


def ChatOllama(*args, **kwargs):
    """Lazily import ChatOllama (keeps langchain_ollama optional)."""
    try:
        from langchain_ollama import ChatOllama as _ChatOllama
    except ImportError as exc:
        from ui.console import console
        from utils.optional_dependencies import handle_missing_library

        if not handle_missing_library(
            "langchain_ollama", console=console, command="Ollama provider"
        ):
            raise ImportError(
                "Ollama support is an optional extra: `pip install 'private-agent[ollama]'`."
            ) from exc
        from langchain_ollama import ChatOllama as _ChatOllama
    return _ChatOllama(*args, **kwargs)


def _local_endpoint_capability_overrides(base_url: str) -> dict | None:
    """Return the configured `capabilities` override for a local endpoint."""
    model_config = APP_CONFIG.get("models", {})
    endpoints = []
    if isinstance(model_config, dict):
        endpoints.extend(model_config.get("local_openai_compatible_endpoints", []))
        endpoints.extend(model_config.get("endpoints", []))
    for entry in endpoints if isinstance(endpoints, list) else []:
        if (
            isinstance(entry, dict)
            and isinstance(entry.get("base_url"), str)
            and entry["base_url"].rstrip("/") == base_url.rstrip("/")
            and isinstance(entry.get("capabilities"), dict)
        ):
            return entry["capabilities"]
    return None


def inspect_openai_compatible_model_capabilities(
    runtime: LocalRuntime, model_name: str
) -> dict[str, bool | None | int]:
    """Detect capabilities of a model served by a local OpenAI-compatible runtime."""
    if getattr(runtime, "kind", "") == "debug":
        from .providers.debug_model import debug_capabilities

        return debug_capabilities()
    return detect_openai_compatible_capabilities(
        model_name,
        base_url=runtime.base_url,
        client_factory=public_only_sync_client,
        capability_cache=_MODEL_CAPABILITIES_CACHE,
        max_cache_entries=MAX_MODEL_CAPABILITY_CACHE_ENTRIES,
        overrides=_local_endpoint_capability_overrides(runtime.base_url),
        catalog=_MODEL_CATALOG,
    )


def inspect_openai_compatible_model_record(
    runtime: LocalRuntime, model_name: str
) -> ModelRecord:
    """Return the catalog record (limits, role, modalities) for a model."""
    for record in getattr(runtime, "records", ()) or ():
        _MODEL_CATALOG.put(record)
    return detect_openai_compatible_model_record(
        model_name,
        base_url=runtime.base_url,
        client_factory=public_only_sync_client,
        catalog=_MODEL_CATALOG,
        overrides=_local_endpoint_capability_overrides(runtime.base_url),
    )


def _effective_context_window(
    capabilities: dict,
    record: ModelRecord | None = None,
    *,
    ceiling_context: int | None = None,
) -> int:
    context_ceiling = (
        MAX_CONTEXT_TOKENS if ceiling_context is None else int(ceiling_context)
    )
    if isinstance(record, ModelRecord):
        return record.effective_limits(
            ceiling_context=context_ceiling,
            ceiling_output=MAX_OUTPUT_TOKENS,
        ).context
    declared = capabilities.get("context_window")
    if isinstance(declared, int) and not isinstance(declared, bool) and declared > 0:
        return min(context_ceiling, declared)
    return context_ceiling


def request_limits_for_provider(
    provider_type: str,
    runtime: LocalRuntime | None,
    model_name: str,
    capabilities: dict,
    *,
    ceiling_context: int | None = None,
    ceiling_output: int | None = None,
) -> RequestLimits:
    """Resolve limits for the selected provider (catalog-aware for local)."""
    context_ceiling = (
        MAX_CONTEXT_TOKENS if ceiling_context is None else int(ceiling_context)
    )
    output_ceiling = (
        MAX_OUTPUT_TOKENS if ceiling_output is None else int(ceiling_output)
    )
    if provider_type == "local" and runtime is not None:
        return request_limits_for_model(
            runtime,
            model_name,
            capabilities,
            ceiling_context=context_ceiling,
            ceiling_output=output_ceiling,
        )
    context = _effective_context_window(capabilities, ceiling_context=context_ceiling)
    return RequestLimits(
        context=context,
        input_tokens=context,
        output_tokens=min(output_ceiling, context),
    )


def request_limits_for_model(
    runtime: LocalRuntime,
    model_name: str,
    capabilities: dict,
    *,
    ceiling_context: int | None = None,
    ceiling_output: int | None = None,
) -> RequestLimits:
    """Resolve request limits for a local model from the catalog."""
    context_ceiling = (
        MAX_CONTEXT_TOKENS if ceiling_context is None else int(ceiling_context)
    )
    output_ceiling = (
        MAX_OUTPUT_TOKENS if ceiling_output is None else int(ceiling_output)
    )
    record = _MODEL_CATALOG.get(model_name, runtime.base_url)
    if record is None:
        record = next(
            (
                candidate
                for candidate in (getattr(runtime, "records", ()) or ())
                if candidate.model_id == model_name
            ),
            None,
        )
    if record is not None:
        return record.effective_limits(
            ceiling_context=context_ceiling,
            ceiling_output=output_ceiling,
        )
    context = _effective_context_window(capabilities, ceiling_context=context_ceiling)
    return RequestLimits(
        context=context,
        input_tokens=context,
        output_tokens=min(output_ceiling, context),
    )


def get_robust_chat_model(
    primary_model_name: str,
    fallback_model_name: str,
    tools: Sequence[Any] | None = None,
    *,
    temperature: float = MODEL_TEMPERATURE,
    base_url: str = OLLAMA_BASE_URL,
    thinking: bool | str | None = None,
):
    """Compatibility entry point for robust local model construction."""
    return _create_robust_local_chat_model(
        primary_model_name,
        fallback_model_name,
        tools,
        temperature=temperature,
        base_url=base_url,
        acceleration_mode=HARDWARE_ACCELERATION_MODE,
        thinking=thinking,
        chat_model_factory=ChatOllama,
        client_kwargs=ollama_langchain_client_kwargs,
        acceleration_options=ollama_acceleration_options,
        track_clients=track_ollama_http_clients,
        console=console,
        max_output_tokens=MAX_OUTPUT_TOKENS,
        context_window=MAX_CONTEXT_TOKENS,
    )


def _make_online_chat_model(base_url: str, model_name: str, api_key: str):
    global _MODEL_CONSTRUCTION_COUNT
    _MODEL_CONSTRUCTION_COUNT += 1
    with contextlib.suppress(Exception):
        _SESSION_STATS.model_constructions += 1
    from langchain_openai import ChatOpenAI

    return _create_openai_compatible_chat_model(
        base_url,
        model_name,
        api_key,
        temperature=MODEL_TEMPERATURE,
        request_timeout=ONLINE_REQUEST_TIMEOUT,
        max_retries=ONLINE_MAX_RETRIES,
        max_tokens=min(MAX_OUTPUT_TOKENS, max(1, MAX_CONTEXT_TOKENS // 3)),
        chat_model_factory=ChatOpenAI,
        sync_client_factory=public_only_sync_client,
        async_client_factory=_public_only_async_client,
    )


def _make_local_openai_compatible_chat_model(base_url: str, model_name: str):
    """Build a local OpenAI-compatible client without a real credential."""
    return _make_online_chat_model(base_url, model_name, "local-runtime")


def _make_selected_local_chat_model(
    runtime: LocalRuntime,
    model_name: str,
    *,
    thinking_enabled: bool,
    thinking_effort: str,
    capabilities: dict,
    api_mode: str | None = None,
):
    """Build a chat model using the configured provider API surface."""
    if getattr(runtime, "kind", "") == "debug":
        from .providers.debug_model import DebugChatModel

        return DebugChatModel()
    mode = str(api_mode or PROVIDER_API_MODE).strip().lower()
    if mode in {"completions", "responses"}:
        return TransportChatModel(
            runtime.base_url,
            model_name,
            api_mode=mode,
            api_key="local-runtime",
            timeout=float(ONLINE_REQUEST_TIMEOUT),
            client_factory=public_only_sync_client,
        )
    if not _is_loopback_url(runtime.base_url):
        console.print(
            f"[warning][Remote host][/warning] {runtime.base_url} is not on this "
            "machine; prompts and model responses leave the local device."
        )
    return _make_local_openai_compatible_chat_model(runtime.base_url, model_name)


def _configured_endpoint_models(entry: dict[str, Any]) -> tuple[str, ...] | None:
    """Return explicitly configured model names for an endpoint, if any."""
    if not isinstance(entry, dict):
        return None
    raw_models = entry.get("models", entry.get("model"))
    if isinstance(raw_models, str):
        raw_models = [raw_models]
    if isinstance(raw_models, list):
        models = tuple(
            str(model).strip()
            for model in raw_models
            if isinstance(model, str) and str(model).strip()
        )
        if models:
            return models
    return None


def _discover_available_local_runtimes() -> list[LocalRuntime]:
    """Probe OpenAI-compatible endpoints configured in the local config file."""
    registry = EndpointRegistry.from_config(APP_CONFIG)
    configured_entries = [
        {
            "name": endpoint.name,
            "base_url": endpoint.base_url,
            "models": list(endpoint.models),
        }
        for endpoint in registry.endpoints
        if endpoint.enabled and remote_allowed(endpoint)
    ]
    allow_remote = any(
        not is_loopback_url(endpoint.base_url)
        for endpoint in registry.endpoints
        if endpoint.enabled
    )
    runtimes = discover_local_runtimes(
        None,
        configured_entries,
        client_factory=public_only_sync_client,
        allow_remote=allow_remote,
    )

    # Apply explicitly configured model names, allowing provider-only entries to
    # use the models reported by the endpoint.
    by_url = {
        str(entry.get("base_url", "")).rstrip("/"): entry
        for entry in configured_entries
        if isinstance(entry.get("base_url"), str)
    }
    result: list[LocalRuntime] = []
    for runtime in runtimes:
        entry = by_url.get(runtime.base_url.rstrip("/"))
        configured_models = (
            _configured_endpoint_models(entry) if entry is not None else None
        )
        if configured_models is not None:
            result.append(
                LocalRuntime(
                    name=runtime.name,
                    kind="openai-compatible",
                    base_url=runtime.base_url,
                    models=configured_models,
                    embedding_models=runtime.embedding_models,
                    reranker_models=runtime.reranker_models,
                    records=runtime.records,
                )
            )
        else:
            result.append(
                LocalRuntime(
                    name=runtime.name,
                    kind="openai-compatible",
                    base_url=runtime.base_url,
                    models=runtime.models,
                    embedding_models=runtime.embedding_models,
                    reranker_models=runtime.reranker_models,
                    records=runtime.records,
                )
            )
    return result


def select_online_model(use_saved_details: bool | None = None):
    return _select_online_model(
        app_config=APP_CONFIG,
        console=console,
        is_interactive=sys.stdin.isatty,
        validate_base_url=_validate_online_base_url,
        check_connection=check_internet_connection,
        connection_timeout=INTERNET_CHECK_TIMEOUT,
        get_api_key=getpass,
        model_list_timeout=ONLINE_MODEL_LIST_TIMEOUT,
        model_list_limit=ONLINE_MODEL_LIST_LIMIT,
        public_sync_client=public_only_sync_client,
        model_factory=_make_online_chat_model,
        permission_override=ONLINE_PERMISSION_OVERRIDE,
        use_saved_details=use_saved_details,
        max_tool_iterations=MAX_TOOL_ITERATIONS,
        max_tool_calls=MAX_TOOL_CALLS,
    )


def fetch_local_chat_models() -> list[str]:
    """Return chat model names advertised by every reachable local runtime."""
    try:
        runtimes = _discover_available_local_runtimes()
    except (ValueError, OSError) as e:  # noqa: BLE001 - discovery boundary
        console.print(
            f"[error][Warning] Could not discover local runtimes: {e}[/error]"
        )
        return []
    chat_models: list[str] = []
    seen: set[str] = set()
    for runtime in runtimes:
        for model_name in getattr(runtime, "models", ()) or ():
            if not model_name or model_name in seen:
                continue
            seen.add(model_name)
            chat_models.append(model_name)
    return chat_models


_public_only_async_client = _LazyProxy("tools", "_public_only_async_client")
check_internet_connection = _LazyProxy("tools", "check_internet_connection")
ollama_client_kwargs = _LazyProxy("tools", "ollama_client_kwargs")
ollama_langchain_client_kwargs = _LazyProxy("tools", "ollama_langchain_client_kwargs")
public_only_sync_client = _LazyProxy("tools", "public_only_sync_client")
track_ollama_http_clients = _LazyProxy("tools", "track_ollama_http_clients")
