"""Typed, validated settings derived from the per-user configuration."""

from __future__ import annotations

import pathlib
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .defaults import (
    DEFAULT_CONFIG,
    DEFAULT_PATHS,  # noqa: F401  (re-exported for compatibility)
    DEFAULT_SYSTEM_PROMPT,  # noqa: F401  (re-exported for compatibility)
    DEFAULT_SYSTEM_PROMPT_PATH,  # noqa: F401  (re-exported for compatibility)
)


def default_for(section: str, key: str) -> Any:
    """Return the generated default for one settings key; defaults live once."""
    return DEFAULT_CONFIG[section][key]


def config_section(config: Mapping[str, Any], name: str) -> Mapping[str, Any]:
    """Return one config section, tolerating missing or malformed values."""
    value = config.get(name, {})
    return value if isinstance(value, Mapping) else {}


def configured_str(
    config: Mapping[str, Any],
    section: str,
    key: str,
    default: str,
) -> str:
    """Return a stripped string setting, tolerating missing or malformed values."""
    raw = config_section(config, section).get(key, default)
    return str(raw).strip()


def configured_choice(
    config: Mapping[str, Any],
    section: str,
    key: str,
    default: str,
    choices: tuple[str, ...],
) -> str:
    """Return a lower-cased setting, falling back to `default` when unknown."""
    value = configured_str(config, section, key, default).lower()
    return value if value in choices else default


def configured_path(value: Any, default: str) -> str:
    """Expand config paths and anchor relative paths to the user's home."""
    path = pathlib.Path(str(value or default)).expanduser()
    if not path.is_absolute():
        path = pathlib.Path.home() / path
    return str(path.resolve())


def positive_int(config: Mapping[str, Any], key: str, default: int) -> int:
    try:
        value = int(config.get(key, default))
        return value if value > 0 else default
    except TypeError, ValueError:
        return default


def positive_float(config: Mapping[str, Any], key: str, default: float) -> float:
    try:
        value = float(config.get(key, default))
        return value if value > 0 else default
    except TypeError, ValueError:
        return default


def configured_int(
    config: Mapping[str, Any], section: str, key: str, default: int
) -> int:
    try:
        value = int(config_section(config, section).get(key, default))
        return value if value > 0 else default
    except AttributeError, TypeError, ValueError:
        return default


def configured_nonnegative_int(
    config: Mapping[str, Any], section: str, key: str, default: int
) -> int:
    try:
        value = int(config_section(config, section).get(key, default))
        return value if value >= 0 else default
    except AttributeError, TypeError, ValueError:
        return default


def configured_int_range(
    config: Mapping[str, Any],
    section: str,
    key: str,
    default: int,
    minimum: int,
    maximum: int,
) -> int:
    value = configured_int(config, section, key, default)
    return value if minimum <= value <= maximum else default


def configured_bool(
    config: Mapping[str, Any], section: str, key: str, default: bool
) -> bool:
    value = config_section(config, section).get(key, default)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"true", "1", "yes", "on"}:
            return True
        if normalized in {"false", "0", "no", "off"}:
            return False
        return default
    return value if isinstance(value, bool) else default


def configured_float(
    config: Mapping[str, Any], section: str, key: str, default: float
) -> float:
    try:
        value = float(config_section(config, section).get(key, default))
        return value if value > 0 else default
    except AttributeError, TypeError, ValueError:
        return default


# Flat legacy keys that used to be read directly from the config root. The
# categorized default config stores the same values under a section, so a flat key
# is only consulted when that section does not set the canonical key.
_LEGACY_FLAT_KEYS: dict[str, tuple[str, str]] = {
    "default_db_path": ("paths", "database"),
    "workspace_root": ("paths", "workspace"),
    "code_output_root": ("paths", "code_output"),
    "embedding_model": ("models", "embedding_model"),
    "ollama_base_url": ("models", "ollama_base_url"),
    "ollama_base_urls": ("models", "ollama_base_urls"),
    "hardware_acceleration": ("models", "hardware_acceleration"),
    "preferred_model": ("models", "preferred_model"),
    "max_tool_iterations": ("agent", "max_tool_iterations"),
    "max_tool_calls": ("agent", "max_tool_calls"),
    "max_task_seconds": ("agent", "max_task_seconds"),
    "max_tool_output_chars": ("agent", "max_tool_output_chars"),
    "max_history_messages": ("agent", "max_history_messages"),
    "max_context_tokens": ("agent", "max_context_tokens"),
    "conversation_retention_days": ("memory", "conversation_retention_days"),
    "episode_retention_days": ("memory", "episode_retention_days"),
    "registered_skill_retention_days": ("memory", "registered_skill_retention_days"),
    "task_stale_after_days": ("memory", "task_stale_after_days"),
    "max_summary_chars": ("memory", "max_summary_chars"),
    "max_network_concurrency": ("network", "max_concurrent_requests"),
    "network_request_timeout": ("network", "request_timeout_seconds"),
    "rag_max_file_bytes": ("rag", "max_file_bytes"),
    "rag_max_corpus_bytes": ("rag", "max_corpus_bytes"),
    "rag_max_pdf_pages": ("rag", "max_pdf_pages"),
    "rag_max_documents": ("rag", "max_documents"),
    "enable_web_research": ("network", "web_research_enabled"),
    "web_research_consent": ("network", "web_research_consent"),
    "internet_check_host": ("network", "internet_check_host"),
    "internet_check_port": ("network", "internet_check_port"),
    "internet_check_timeout": ("network", "internet_check_timeout_seconds"),
    "thinking_toggle_default": ("models", "thinking_enabled_by_default"),
    "thinking_effort_default": ("models", "thinking_effort"),
    "agent_permission_mode": ("agent", "permission_mode"),
    "DEBUG_LOG_ENABLED": ("logging", "debug_enabled"),
    "mcpServers": ("mcp", "servers"),
    "mcp_auto_approve_tools": ("mcp", "auto_approve_tools"),
}


def materialize_legacy_keys(config: Mapping[str, Any]) -> dict[str, Any]:
    """Copy flat legacy keys into their section when the section key is unset."""
    materialized = dict(config)
    for legacy_key, (section, key) in _LEGACY_FLAT_KEYS.items():
        if legacy_key not in config:
            continue
        values = dict(config_section(materialized, section))
        values.setdefault(key, config[legacy_key])
        materialized[section] = values
    return materialized


def first_configured_bool(
    config: Mapping[str, Any],
    candidates: tuple[tuple[str, str], ...],
    default: bool,
) -> bool:
    """Return the first explicitly configured alias, so false can defeat defaults."""
    for section, key in candidates:
        if key in config_section(config, section):
            return configured_bool(config, section, key, default)
    return default


def resolve_config_values(
    config: Mapping[str, Any],
    *,
    default_paths: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Resolve one merged config mapping into validated, runtime-ready values."""
    from .resolvers.values import resolve_config_values as _resolve

    return _resolve(config, default_paths=default_paths)


@dataclass(frozen=True)
class Settings:
    """Validated runtime settings, one field per runtime constant."""

    default_db_path: str
    workspace_root_default: str
    code_output_root: str
    skills_folder_default: str
    rag_docs_default: str
    model_temperature: float
    online_permission_override: bool
    thinking_override: bool
    embedding_model: str
    embedding_provider: str
    embedding_base_url: str
    rag_index_path: str
    ollama_base_url: str
    ollama_base_urls: list[str]
    hardware_acceleration_mode: str
    preferred_model: str | None
    max_tool_iterations: int
    max_tool_calls: int
    max_task_seconds: int
    max_tool_output_chars: int
    max_history_messages: int
    max_context_tokens: int
    max_output_tokens: int
    streaming_output: bool
    visible_reasoning: bool
    verbose_timings: bool
    status_bar: bool
    show_welcome_screen: bool
    informative_prompt: bool
    show_turn_divider: bool
    show_turn_stats: bool
    grouped_help: bool
    system_prompt: str
    permission_allow_rules: list
    permission_deny_rules: list
    approved_extra_folders: list
    sandbox_network_default: bool
    project_instructions_file: str | None
    conversation_retention_days: Any
    episode_retention_days: Any
    registered_skill_retention_days: Any
    task_stale_after_days: Any
    max_summary_chars: int
    max_learned_item_chars: int
    max_resume_state_chars: int
    max_memory_context_tokens: int
    max_relevant_episodes: int
    learned_item_expiry_days: int
    learned_item_review_days: int
    default_history_messages: int
    default_episodic_summaries: int
    max_network_concurrency: int
    network_request_timeout: int
    rag_max_file_bytes: int
    rag_max_corpus_bytes: int
    rag_max_pdf_pages: int
    rag_max_documents: int
    rag_chunk_size_chars: int
    rag_chunk_overlap_chars: int
    chunking_strategy: str
    chunking_unit: str
    chunking_size: int
    chunking_overlap: int
    chunking_min_chunk_chars: int
    chunking_separators: tuple[str, ...]
    chunking_semantic_percentile: float
    chunking_semantic_buffer: int
    chunking_semantic_max_sentences: int
    rag_similarity_results: int
    rag_sqlite_max_rows_per_table: int
    rag_file_types: list[str]
    rag_sqlite_rows_per_chunk: int
    rag_sqlite_max_cell_chars: int
    rag_auto_refresh_seconds: int
    enable_web_research: bool
    web_research_consent: str
    internet_check_host: str
    internet_check_port: int
    internet_check_timeout: float
    override_tool_list: frozenset[str]
    sandbox_extra_risky_programs: list[str]
    sandbox_extra_system_paths: list[str]
    rag_excluded_file_types: list[str]
    thinking_toggle_default: bool
    thinking_effort_default: str
    agent_permission_mode: str
    debug_log_enabled: bool
    debug_log_level: str
    mcp_servers: dict[str, Any]
    mcp_auto_approve_tools: set[str]
    online_request_timeout: int
    online_model_list_timeout: int
    online_max_retries: int
    online_model_list_limit: int
    provider_api_mode: str
    raw_completions_enabled: bool
    max_model_capability_cache_entries: int
    max_webpage_bytes: int
    max_download_bytes: int
    max_http_redirects: int
    max_search_query_chars: int
    max_search_results: int
    search_provider: str
    searxng_url: str
    geocoding_url: str
    forecast_url: str
    archive_url: str
    ip_geolocation_urls: list[str]
    location_max_response_bytes: int
    weather_max_days: int
    weather_past_days: int
    tokenizer_encoding: str
    search_fallback: bool
    max_fetched_webpage_chars: int
    max_read_file_bytes: int
    file_read_chunk_bytes: int
    binary_probe_bytes: int
    shell_command_timeout: int
    default_history_read_limit: int
    max_skill_name_chars: int
    max_stream_timeout: int
    max_captured_image_bytes: int
    max_decoded_image_pixels: int
    max_media_file_bytes: int
    max_images_per_turn: int
    max_microphone_seconds: int
    max_video_seconds: int
    default_microphone_seconds: float
    microphone_sample_rate: int
    default_camera_device_index: int
    max_camera_device_index: int
    max_microphone_device_index: int
    max_image_width: int
    max_image_height: int
    jpeg_quality: int
    max_skill_description_chars: int
    max_skill_instruction_chars: int
    max_skill_preview_chars: int
    skill_max_iterations: int
    skill_description_preview_chars: int
    skill_relevance_threshold: float
    skill_relevance_exact_match_score: float
    skill_relevance_prefix_match_score: float
    skill_relevance_word_match_score: float
    skill_relevance_embedding_threshold: float
    rag_context_results: int
    rag_documents_only: bool
    rag_relevance_threshold: float
    rag_include_coding_guidance: bool
    rerank_mode: str
    rerank_model: str
    rerank_timeout_seconds: float
    rerank_top_n: int
    rerank_max_candidates: int
    rerank_local_threshold: int
    rerank_cache_entries: int
    rerank_breaker_failures: int
    rerank_breaker_cooldown_seconds: float
    summary_prompt_sentences: int
    context_compaction_threshold: float
    context_keep_recent_messages: int
    context_summary_chars: int
    context_engine_enabled: bool
    context_engine_profile: str
    context_safety_margin_tokens: int
    context_output_reserve_ratio: float
    context_kv_cache_enabled: bool
    context_kv_cache_provider_hints: str
    context_kv_cache_min_prefix_tokens: int
    code_task_git_timeout: int
    code_task_test_timeout: int
    code_task_sandbox_cpu_seconds: int
    code_task_sandbox_address_space_bytes: int
    code_task_sandbox_process_count: int
    code_task_sandbox_file_size_bytes: int
    code_task_test_commands: list[list[str]]
    code_task_success_output_chars: int
    code_task_failure_output_chars: int
    context_compaction_source_tokens: int
    tool_result_preview_chars: int
    tool_argument_preview_chars: int
    search_max_files: int
    search_max_bytes: int
    search_output_chars: int
    task_citation_budget_chars: int

    @classmethod
    def from_config(
        cls,
        config: Mapping[str, Any],
        *,
        default_paths: Mapping[str, str] | None = None,
    ) -> Settings:
        """Build typed settings from a merged configuration mapping."""
        return cls(**resolve_config_values(config, default_paths=default_paths))
