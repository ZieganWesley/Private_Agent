# Configuration

Private Agent combines three layers:

1. a per-user configuration file at
   `~/.config/private_agent/private_config.conf`;
2. optional project files at `.private_agent/settings.json` and
   `.private_agent/settings.local.json`;
3. environment variables and one-off CLI flags.

The user file is section-based INI, created with defaults and mode `0600` on
first run. A legacy `private_config.json` is migrated once and rewritten in the
new format. JSON is still accepted when `PRIVATE_AGENT_CONFIG` or `--config`
points at a `.json` file, and project files stay JSON.

Run `private-agent --doctor` for platform, dependency, endpoint and path
diagnostics. The application also warns and falls back to defaults when the
user file cannot be parsed, so a malformed configuration does not prevent the
session from starting.

## File locations

| Path | Purpose |
|---|---|
| `~/.config/private_agent/private_config.conf` | User configuration (created with defaults on first run, mode `0600`). |
| `$PRIVATE_AGENT_CONFIG` | Overrides the user configuration path when set to a file path. |
| `<workspace>/.private_agent/settings.json` | Project configuration, deep-merged over the user file. |
| `<workspace>/.private_agent/settings.local.json` | Machine-local project overrides, merged last. |
| `private-agent --config <path>` | One-off override for a session; sets `PRIVATE_AGENT_CONFIG`. |

Unknown sections and unknown keys are preserved when the user file is
rewritten. Sections are merged key by key, so a partial file is valid.

## Format

In `.conf` files each section starts with `[name]`, and each setting is a
`key = value` line:

```ini
# Private Agent Configuration
# Values that start with {, [, " or a digit are parsed as JSON.

[paths]
workspace = .
database = ~/.config/private_agent/memory/private_agent.db

[models]
endpoints = [{"name": "workstation", "base_url": "http://127.0.0.1:8080/v1", "roles": ["chat", "embedding", "rerank"], "models": ["qwen3-8b"], "max_context_tokens": 16384, "request_timeout_seconds": 60}]
online_endpoints = [{"name": "primary", "base_url": "https://api.openai.com/v1", "api_key_env": "OPENAI_API_KEY", "models": ["gpt-4o-mini"]}]
preferred_online_endpoint = primary
provider_api_mode = chat
online_model = gpt-4o-mini

[rag]
embedding_provider = auto
embedding_base_url = http://127.0.0.1:8080/v1
rerank_mode = auto
rerank_local_threshold = 20

[agent]
permission_mode = auto
max_context_tokens = 16384
```

- `true`/`false` and `null` are parsed as JSON literals; integers and floats
  become numbers.
- Arrays and objects use JSON syntax and must stay on one line in `.conf`.
- Quote a string when it starts with a digit or looks like `true`, `false` or
  `null`.
- A `#` or `;` starts a comment outside quotes and JSON brackets. Same-line
  comments after values are ignored.
- The generated file adds a trailing comment such as
  `# type: str | values: low, medium, high` to document the accepted value.
- Unknown sections and keys are retained when the file is rewritten.

A `.json` user file uses the same section names as top-level objects (for
example `{"agent": {"max_context_tokens": 16384}}`). The generated defaults are
also valid JSON when the configured path ends in `.json`.

## Endpoint lists

### `[models] endpoints`

The preferred way to describe every server. Each entry accepts:

| Field | Values | Meaning |
|---|---|---|
| `name` | string, up to 64 chars | Label shown in selection and diagnostics. Defaults to `endpoint-N`. |
| `base_url` | `http(s)://host[:port][/path]` | OpenAI-compatible root. HTTPS is required for remote hosts; HTTP is allowed for loopback addresses. |
| `roles` | array of `chat`, `embedding`, `rerank`, `native` | Which work this server may do. Defaults to `["chat"]`. A server can serve several roles. |
| `models` | array of strings | Model identifiers to suggest; discovery still lists `/models` at runtime. |
| `enabled` | `true` / `false` | A disabled endpoint is never selected. |
| `allow_remote` | `true` / `false` | Permit a non-loopback host for this endpoint. |
| `max_context_tokens` | positive integer | Overrides the detected context window. |
| `max_output_tokens` | positive integer | Caps generated tokens for this endpoint. |
| `request_timeout_seconds` | positive number | Per-request timeout; defaults to 30. |
| `auth_header_env` | environment variable name | Sends `Authorization: <value>` read from the environment. The value is never stored in config. |
| `tls_verify` | `true` / `false` | Verify TLS certificates; keep `true` outside local testing. |

### `[models] local_openai_compatible_endpoints`

Legacy local-server list, still fully supported. Entries default to all four
roles and accept the same fields as `endpoints`. Use this list for locally
hosted servers that predate `[models] endpoints`.

### `[models] ollama_base_url` / `ollama_base_urls`

Legacy Ollama URLs. They are mirrored into
`local_openai_compatible_endpoints` as an `Ollama` entry with the `/v1` suffix
and every role, so one list describes all local servers. An existing entry for
the same URL is never duplicated. `ollama_base_urls` accepts an array and
numbers additional entries `Ollama 2`, `Ollama 3`, and so on.

The default file contains both representations:

```ini
[models]
ollama_base_url = http://localhost:11434
local_openai_compatible_endpoints = [{"name": "LM Studio", "base_url": "http://127.0.0.1:1234/v1"}, {"name": "llama.cpp", "base_url": "http://127.0.0.1:8080/v1"}, {"name": "Ollama", "base_url": "http://localhost:11434/v1"}]
```

### `[models] online_endpoints`

Remote OpenAI-compatible endpoints, one entry per account or gateway. The
session chooses `preferred_online_endpoint` by name; when it is unset the first
enabled entry is used, and with several configured endpoints the interactive
selector offers a numbered choice.

| Field | Values | Meaning |
|---|---|---|
| `name` | string | Name used by `preferred_online_endpoint`. Defaults to `online-N`. |
| `base_url` | `https://host/v1` | Remote base URL. HTTPS is required; HTTP is accepted only for loopback. `/v1` is appended when missing. |
| `api_key` | string | Key stored in the config file. Prefer `api_key_env`. |
| `api_key_env` | environment variable name | Reads the key from the environment at startup. |
| `models` | array of strings | Suggested model identifiers; the first is the default when listing fails. |
| `enabled` | `true` / `false` | Skip this endpoint without deleting it. |

### `[models] online_base_url` / `online_api_key`

The legacy single-endpoint pair. It becomes the `OpenAI` online endpoint unless
`online_endpoints` already lists the same URL, so existing files keep working.
`preferred_online_endpoint` is empty by default.

## `[models]` — models and providers

| Key | Default | Accepted values |
|---|---|---|
| `embedding_model` | `"nomic-embed-text"` | string |
| `endpoint_probe_ttl_seconds` | `300` | How long a reachable-endpoint result is cached. |
| `endpoints` | `[]` | array of endpoint objects; see above. |
| `hardware_acceleration` | `"auto"` | `auto`, `cpu` or `accelerator`; recorded policy for local runtimes. |
| `local_openai_compatible_endpoints` | LM Studio, llama.cpp and Ollama entries | array of endpoint objects; see above. |
| `ollama_base_url` | `"http://localhost:11434"` | string |
| `online_api_key` | `null` | Legacy single online key; prefer `online_endpoints[].api_key_env`. |
| `online_base_url` | `"https://api.openai.com/v1"` | Legacy single online URL, mirrored into `online_endpoints`. |
| `online_endpoints` | `[]` | array of remote endpoint objects; see above. |
| `online_max_retries` | `1` | Retries after a failed online request; `0` disables retries. |
| `online_model` | `null` | Pre-selected online model identifier or `null`. |
| `online_model_list_limit` | `30` | How many models the online picker lists. |
| `online_model_list_timeout_seconds` | `10` | Timeout for `GET /models` during online setup. |
| `online_permission_override` | `false` | `true` allows online providers without the per-session confirmation prompt. |
| `online_request_timeout_seconds` | `60` | Timeout for online chat requests. |
| `preferred_model` | `null` | Model to preselect when a provider starts, or `null`. |
| `preferred_online_endpoint` | `""` | Name of the online endpoint to use; empty means the first enabled entry. |
| `provider_api_mode` | `"chat"` | `chat`, `completions` or `responses`; `chat` is the default chat-completions API. |
| `raw_completions_enabled` | `false` | `true` enables raw `/v1/completions` for titles and short internal summaries. |
| `temperature` | `0.1` | Sampling temperature, typically `0.0` to `1.5`. |
| `thinking_effort` | `"medium"` | `low`, `medium` or `high`. |
| `thinking_enabled_by_default` | `false` | Start sessions with thinking enabled. |
| `thinking_override` | `false` | Keep thinking commands enabled for providers that do not advertise support. |
| `tokenizer_encoding` | `"cl100k_base"` | Tokenizer encoding used for offline token counts. |

## `[agent]` — loop, context and terminal behaviour

| Key | Default | Accepted values |
|---|---|---|
| `context_compaction_threshold` | `0.8` | Fraction `0`-`1` of the context budget that triggers compaction. |
| `context_engine_enabled` | `false` | `true` enables the profile-aware context engine. |
| `context_engine_profile` | `"auto"` | `auto`, `chat`, `coding`, `research` or `memory`. |
| `context_keep_recent_messages` | `6` | Messages always kept verbatim during compaction. |
| `context_output_reserve_ratio` | `0.33` | Share of the window reserved for the response, `0`-`1`. |
| `context_safety_margin_tokens` | `0` | Extra tokens kept free at the end of the prompt. |
| `context_summary_chars` | `1500` | Maximum characters of a compaction summary. |
| `compaction_source_tokens` | `0` | Optional source-token budget for compaction; `0` uses the context policy. |
| `grouped_help` | `true` | Group `/help` output by command family. |
| `informative_prompt` | `true` | Show the mode and permission hint in the input prompt. |
| `kv_cache_enabled` | `false` | `true` records KV-cache hints for local servers. |
| `kv_cache_min_prefix_tokens` | `1024` | integer greater than 0 |
| `kv_cache_provider_hints` | `"auto"` | `auto`, `on` or `off`. |
| `max_context_tokens` | `12000` | Prompt budget in tokens. |
| `max_history_messages` | `20` | Hard cap on retained chat messages. |
| `max_model_capability_cache_entries` | `128` | integer greater than 0 |
| `max_output_tokens` | `2048` | Generation cap, `1` to `32768`. |
| `max_task_seconds` | `600` | Wall-clock budget for one request. |
| `max_tool_calls` | `60` | Total tool calls per turn (local runtimes always; online sessions only with consent). |
| `max_tool_iterations` | `15` | Tool round-trips per user turn (local runtimes always; online sessions only with consent). |
| `max_tool_output_chars` | `12000` | integer greater than 0 |
| `permission_mode` | `"auto"` | `manual`, `auto` or `full`. |
| `project_instructions_file` | `"AGENTS.md"` | Project instruction file name, e.g. `AGENTS.md`. |
| `rag_context_results` | `5` | RAG passages added to each turn. |
| `rag_documents_only` | `false` | `true` answers only from indexed documents. |
| `show_turn_divider` | `true` | Draw the separator before a turn. |
| `show_turn_stats` | `true` | Include timing/token statistics in the `[Turn]` summary. |
| `show_welcome_screen` | `true` | Show the startup welcome panel. |
| `status_bar` | `true` | Enable the live status ribbon. |
| `streaming_output` | `true` | `true` streams tokens as they arrive. |
| `summary_prompt_sentences` | `2` | integer greater than 0 |
| `system_prompt` | packaged default | System prompt text; empty means the packaged default. |
| `tool_argument_preview_chars` | `200` | Characters of tool arguments shown in the transcript. |
| `tool_result_preview_chars` | `500` | Characters of tool output shown before `/expand`. |
| `verbose_timings` | `false` | Print per-call generation and completion timings. |
| `visible_reasoning` | `false` | `true` shows the model's reasoning when the provider sends it. |

## `[memory]` — retention and summaries

| Key | Default | Accepted values |
|---|---|---|
| `conversation_retention_days` | `0` | integer of 0 or more; `0` keeps conversations. |
| `default_episodic_summaries` | `5` | integer greater than 0 |
| `default_history_messages` | `20` | integer greater than 0 |
| `episode_retention_days` | `0` | integer of 0 or more; `0` keeps episodes. |
| `learned_item_expiry_days` | `365` | integer greater than 0 |
| `learned_item_review_days` | `180` | integer greater than 0 |
| `max_learned_item_chars` | `1000` | integer greater than 0 |
| `max_memory_context_tokens` | `1200` | integer greater than 0 |
| `max_relevant_episodes` | `3` | integer greater than 0 |
| `max_resume_state_chars` | `12000` | integer greater than 0 |
| `max_summary_chars` | `2000` | integer greater than 0 |
| `registered_skill_retention_days` | `0` | integer of 0 or more; `0` keeps skills. |
| `task_stale_after_days` | `0` | integer of 0 or more; `0` disables stale-task expiry. |

## `[paths]`

| Key | Default | Accepted values |
|---|---|---|
| `code_output` | `"~/.config/private_agent/projects"` | string |
| `database` | `"~/.config/private_agent/memory/private_agent.db"` | SQLite file for memory and sessions. |
| `rag_documents` | `"~/.config/private_agent/rag/"` | string |
| `rag_index` | `"~/.config/private_agent/rag/index"` | string |
| `skills` | `"~/.config/private_agent/skills"` | string |
| `workspace` | `"."` | Default workspace root, `.` for the current directory. |

Paths expand `~` and relative paths are anchored to the user's home directory.

## `[permissions]`

| Key | Default | Accepted values |
|---|---|---|
| `allow` | `[]` | Array of permission rules, e.g. `shell:npm test`. |
| `approved_extra_folders` | `[]` | Workspace folders the agent may access. |
| `deny` | `[]` | Array of rules evaluated before `allow`. |
| `sandbox_network` | `false` | Allow network access inside sandboxed commands. |

## `[network]`

| Key | Default | Accepted values |
|---|---|---|
| `archive_url` | Open-Meteo archive URL | Historical weather endpoint. |
| `forecast_url` | Open-Meteo forecast URL | Weather forecast endpoint. |
| `geocoding_url` | Open-Meteo geocoding URL | Location lookup endpoint. |
| `internet_check_host` | `"1.1.1.1"` | string |
| `internet_check_port` | `443` | integer greater than 0 |
| `internet_check_timeout_seconds` | `3.0` | positive number |
| `ip_geolocation_urls` | `["https://ipwho.is/", "https://ipapi.co/json/"]` | Fallback location services. |
| `location_max_response_bytes` | `1048576` | Maximum bytes read from a location service. |
| `max_concurrent_requests` | `4` | integer greater than 0 |
| `max_download_bytes` | `26214400` | integer greater than 0 |
| `max_fetched_webpage_chars` | `12000` | integer greater than 0 |
| `max_http_redirects` | `5` | integer greater than 0 |
| `max_search_query_chars` | `2000` | integer greater than 0 |
| `max_search_results` | `8` | integer greater than 0 |
| `max_stream_timeout_seconds` | `600` | integer greater than 0 |
| `max_webpage_bytes` | `2097152` | integer greater than 0 |
| `request_timeout_seconds` | `30` | integer greater than 0 |
| `search_fallback` | `true` | `true` or `false` |
| `search_provider` | `"auto"` | `auto`, `searxng` or `duckduckgo`. |
| `searxng_url` | `""` | SearxNG base URL; empty disables the SearxNG provider. |
| `weather_max_days` | `16` | Forecast days requested. |
| `weather_past_days` | `90` | Historical days requested. |
| `web_research_consent` | `"ask"` | `ask`, `session` or `never`. |
| `web_research_enabled` | `true` | `true` or `false` |

## `[tools]`

| Key | Default | Accepted values |
|---|---|---|
| `binary_probe_bytes` | `2048` | integer greater than 0 |
| `default_history_read_limit` | `20` | integer greater than 0 |
| `file_read_chunk_bytes` | `65536` | integer greater than 0 |
| `max_read_file_bytes` | `1048576` | Largest file the read tool returns. |
| `override_tool_list` | `[]` | Array of tool names that replaces the default tool set; empty means all. |
| `search_max_bytes` | `16777216` | Total bytes searched per workspace query. |
| `search_max_files` | `10000` | Files visited per workspace query. |
| `search_output_chars` | `12000` | Maximum characters returned by a search. |
| `shell_command_timeout_seconds` | `30` | integer greater than 0 |
| `task_citation_budget_chars` | `10000` | Citation text budget for a task. |

## `[media]`

| Key | Default | Accepted values |
|---|---|---|
| `default_camera_device_index` | `0` | Camera index used when none is given. |
| `default_microphone_seconds` | `5.0` | positive number |
| `jpeg_quality` | `85` | JPEG quality, `1`-`100`. |
| `max_camera_device_index` | `32` | integer greater than 0 |
| `max_captured_image_bytes` | `2097152` | integer greater than 0 |
| `max_decoded_image_pixels` | `20000000` | integer greater than 0 |
| `max_image_height` | `720` | integer greater than 0 |
| `max_image_width` | `1280` | integer greater than 0 |
| `max_images_per_turn` | `3` | integer greater than 0 |
| `max_media_file_bytes` | `26214400` | integer greater than 0 |
| `max_microphone_device_index` | `128` | integer greater than 0 |
| `max_microphone_seconds` | `30` | integer greater than 0 |
| `max_video_seconds` | `120` | integer greater than 0 |
| `microphone_sample_rate` | `16000` | integer greater than 0 |

## `[rag]`

| Key | Default | Accepted values |
|---|---|---|
| `auto_refresh_seconds` | `30` | Re-index interval; `0` disables automatic refresh. |
| `chunk_overlap_chars` | `200` | integer greater than 0 |
| `chunk_size_chars` | `1200` | integer greater than 0 |
| `embedding_base_url` | `"http://127.0.0.1:1234/v1"` | Embedding endpoint when no endpoint role is selected. |
| `embedding_provider` | `"auto"` | `auto`, `local`, `online` or `none`. |
| `excluded_file_types` | `[]` | File extensions skipped by indexing. |
| `file_types` | PDF, text, code, Office, EPUB and SQLite extensions | Array of indexed extensions. |
| `include_coding_guidance` | `true` | `true` adds repository-intelligence guidance to RAG context. |
| `max_corpus_bytes` | `26214400` | Largest total corpus indexed, in bytes (a size cap, not memory). |
| `max_documents` | `20000` | Hard limit on indexed documents. |
| `max_file_bytes` | `5242880` | Largest single file indexed, in bytes. |
| `max_pdf_pages` | `250` | integer greater than 0 |
| `relevance_threshold` | `0.25` | Minimum similarity score, `0` to `1`. |
| `rerank_breaker_cooldown_seconds` | `60` | Seconds before a failed rerank endpoint is tried again. |
| `rerank_breaker_failures` | `3` | Consecutive failures before the circuit breaker opens. |
| `rerank_cache_entries` | `128` | Bounded rerank result cache size. |
| `rerank_local_threshold` | `20` | Candidate count at or below which `auto` mode skips the API. |
| `rerank_max_candidates` | `50` | Upper bound on documents sent to the rerank endpoint. |
| `rerank_mode` | `"auto"` | `api` always calls the rerank endpoint, `local` never does, `auto` calls it only when there are more than `rerank_local_threshold` candidates. |
| `rerank_model` | `""` | Rerank model name; empty uses the rerank endpoint's first advertised model. |
| `rerank_timeout_seconds` | `2.5` | Per-request rerank timeout; a failure falls back to local cosine ordering. |
| `rerank_top_n` | `20` | How many documents the rerank response may keep. |
| `similarity_results` | `6` | Documents retrieved per query. |
| `sqlite_max_cell_chars` | `200` | Maximum characters read from one SQLite cell. |
| `sqlite_max_rows_per_table` | `5000` | integer greater than 0 |
| `sqlite_rows_per_chunk` | `10` | Rows grouped into one indexed chunk. |

## `[chunking]`

| Key | Default | Accepted values |
|---|---|---|
| `chunk_overlap` | `null` | string or `null` |
| `chunk_size` | `null` | string or `null` |
| `min_chunk_chars` | `0` | integer of 0 or more |
| `semantic_breakpoint_percentile` | `90` | integer greater than 0 |
| `semantic_buffer_sentences` | `1` | integer greater than 0 |
| `semantic_max_sentences` | `2000` | integer greater than 0 |
| `separators` | `["\n\n", "\n", ". ", " "]` | Array of split strings, most significant first. |
| `strategy` | `"character"` | `character`, `recursive`, `sentence`, `paragraph`, `token`, `markdown` or `semantic`, depending on available extras. |
| `unit` | `"chars"` | `chars` or `tokens`. |

## `[skills]`

| Key | Default | Accepted values |
|---|---|---|
| `description_preview_chars` | `100` | integer greater than 0 |
| `max_description_chars` | `500` | integer greater than 0 |
| `max_instruction_chars` | `20000` | integer greater than 0 |
| `max_iterations` | `15` | integer greater than 0 |
| `max_name_chars` | `64` | integer greater than 0 |
| `max_preview_chars` | `12000` | integer greater than 0 |
| `relevance_embedding_threshold` | `0.55` | Minimum embedding similarity for a skill match. |
| `relevance_exact_match_score` | `3.0` | positive number |
| `relevance_prefix_match_score` | `2.0` | positive number |
| `relevance_threshold` | `1.5` | positive number |
| `relevance_word_match_score` | `1.0` | number between 0 and 1 |

## `[code_tasks]`

| Key | Default | Accepted values |
|---|---|---|
| `failed_test_output_chars` | `3000` | integer greater than 0 |
| `git_command_timeout_seconds` | `30` | integer greater than 0 |
| `sandbox_address_space_bytes` | `4294967296` | Code-task virtual-memory limit (Linux). |
| `sandbox_cpu_seconds` | `180` | Code-task CPU limit. |
| `sandbox_file_size_bytes` | `536870912` | Largest file a code task may write. |
| `sandbox_process_count` | `128` | Code-task process/thread limit. |
| `successful_test_output_chars` | `6000` | integer greater than 0 |
| `test_command_timeout_seconds` | `180` | integer greater than 0 |
| `test_commands` | `[]` | Array of argument arrays, e.g. `[["pytest", "-q"]]`. |

## `[sandbox]`

| Key | Default | Accepted values |
|---|---|---|
| `extra_risky_programs` | `[]` | Additional programs that always require explicit approval. |
| `extra_system_paths` | `[]` | Additional system paths the sandbox may expose. |

## `[logging]`

| Key | Default | Accepted values |
|---|---|---|
| `debug_enabled` | `0` | `1` or `0`. |
| `level` | `"INFO"` | `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL`. |

## `[hooks]`

`hooks` is an object keyed by hook name. Each hook accepts `command` (shell
string) and an optional timeout; the default is `{}` because no hook runs unless
configured.

```ini
[hooks]
pre_turn = {"command": "scripts/pre-turn.sh", "timeout_seconds": 30}
```

## `[mcp]`

| Key | Default | Accepted values |
|---|---|---|
| `auto_approve_tools` | `[]` | Array of MCP tool names that skip approval. |
| `servers` | `{}` | Object of MCP server definitions keyed by name. |

## `[context_cache]` (legacy)

The `[agent]` section is the canonical home for cache settings. A legacy
`[context_cache]` section is folded into `[agent]` when the same key is not set
there, so old files keep working:

| Key | Default | Accepted values |
|---|---|---|
| `kv_cache_enabled` | `false` | `true` or `false` |
| `kv_cache_min_prefix_tokens` | `1024` | integer greater than 0 |
| `kv_cache_provider_hints` | `"auto"` | `auto`, `on` or `off`; mirrors `agent.kv_cache_provider_hints`. |

## Environment variables

| Variable | Effect |
|---|---|
| `PRIVATE_AGENT_CONFIG` | Configuration file path. |
| `PRIVATE_AGENT_DEBUG` | `1`/`true` enables debug logging for one session. |
| `PRIVATE_AGENT_ACCESSIBLE` | `1` switches the UI to an accessible transcript. |
| `PRIVATE_AGENT_REDUCED_MOTION` | `1` lowers refresh frequency and disables spinner animation. |
| `PRIVATE_AGENT_LIGHT` | Selects the light theme. |
| `PRIVATE_AGENT_SANDBOX_NETWORK` | `1` allows network access for sandboxed commands. |
| `NO_COLOR` | Disables colour output. |
| `OPENAI_API_KEY` | Usable as `online_endpoints[].api_key_env` for an OpenAI endpoint. |
| `PRIVATE_AGENT_SMTP_HOST` | SMTP server for `send_email`. Unset means sending is not configured. |
| `PRIVATE_AGENT_SMTP_PORT` | SMTP port; defaults to `587`. |
| `PRIVATE_AGENT_SMTP_FROM` | Sender address used by `send_email`. |
| `PRIVATE_AGENT_SMTP_USER` | Login name, when the server needs one. |
| `PRIVATE_AGENT_SMTP_PASSWORD` | Login password; read from the environment only. |
| `PRIVATE_AGENT_SMTP_STARTTLS` | `0`/`false` disables STARTTLS; it is on by default. |

Anything named by `api_key_env`, `auth_header_env` or `models.*.api_key_env` is
read from the environment; keys are never written to logs. The SMTP password is
read the same way, and `send_email` never prints it. Without
`PRIVATE_AGENT_SMTP_HOST` and `PRIVATE_AGENT_SMTP_FROM`, `send_email` reports
that sending is not configured and keeps the draft in SQLite.

## Validation rules

- A `.json` user file must contain a single JSON object. A `.conf` file must be
  valid INI with `[section]` headings.
- A syntax error is reported by the loader as a warning, and the session starts
  on defaults. A malformed project file is warned about and ignored.
- Each documented section must be an object; each key should have the type shown
  above. `true`/`false`, `1`/`0`, `yes`/`no` and `on`/`off` are accepted for
  booleans by the typed readers.
- Out-of-range numbers and unknown choices are replaced by the documented
  default by the typed readers instead of failing the session.
- URLs must be `http(s)` with a host and no embedded credentials, query or
  fragment. Remote hosts require HTTPS; loopback hosts may use HTTP.

## Thinking commands

- `[models] thinking_override` (boolean, default `false`) keeps thinking slash
  commands enabled for an online provider that does not advertise support. When
  `false` (default), those commands render struck-through and disabled in help,
  autocomplete and menus, with the reason "disabled: the API endpoint does not
  support this"; invoking one returns a clear disabled reason. See
  [features.md](features.md#disabled-commands-ux).

## Startup selection order and session modes

- **Multi-model RAG selection order**: When multiple embedding or reranker
  models are advertised on configured endpoints, interactive setup prompts in
  sequence — `provider` → `model` → `embedding` (if >1) → `reranker` (if >1) —
  before rendering `Configuration Complete — Ready for Chat`. Single-model or
  zero-model setups skip pre-prompts so no downloads or indexing occur before
  confirmation.
- **Session modes**: Sessions without a RAG knowledge base run in `chat` mode;
  sessions with an active or pending RAG KB run in `rag` mode; mission-based
  agentic turn loops switch the session to `agentic` mode for the mission.

## Unified prompts and maintenance surfaces

- All runtime `[y/N]` / `[Y/n]` confirmation prompts use
  `ui.console.confirm_prompt_text`.
- `/tasks` shares the `rich.table.Table` and command-inventory layout of
  `/maintenance`.
