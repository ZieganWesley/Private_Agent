# Features

Private Agent is a local-first terminal agent. This page lists what ships
today and links to the docs that own each detail.

## Session flow

1. `src/cli.py` parses flags (`--doctor`, `--config`, `--resume`,
   `--list-sessions`, `--session`, `--sandbox-allow-network`, `--light`,
   `--accessible`, `--debug-log`) and starts the session loop. The user
   configuration is section-based `private_config.conf`; project overrides stay
   JSON under `.private_agent/`.
2. `agent/runtime.py` prepares the session and binds the provider; provider and
   model selection live in `agent/provider_selection.py`.
3. `agent/session/session_orchestration.py` starts the chat surface through
   `ui/session_ui.py`, which owns the full-screen layout (ready header,
   conversation pane, input pane, live status ribbon).
4. `agent/turn_executor.py` runs each turn: context assembly, the model call,
   authorized tool calls through the sandbox, and the streaming reply.
5. `agent/command_dispatch.py` handles slash commands; `/mission` and `/stop`
   drive the mission loop and turn control.
6. `database/` persists conversations, episodes, learned items, tasks, skills,
   missions and executed tool calls; `rag/` keeps the local index.

## Documents and tool history

- `index_documents(directory)` indexes a workspace folder, so
  `search_documents` can query it in the same session. The index is keyword
  based when no embedding model is configured and lives in
  `<folder>/.private_agent/document_index`.
- Every executed or blocked tool call is saved to the `tool_calls` SQLite
  table with the session id, turn id, tool name, JSON arguments, a bounded
  result and an `ok`/`error` status. `PersistentMemory.get_tool_calls()` reads
  the rows back. Results longer than `tool_result_preview_chars` end with an
  explicit `[truncated: showing N of M characters]` note.
- When a session resumes (`--continue` or `--resume`), the saved tool calls
  are added to the session's memory context, so the model sees what the
  earlier turns ran. The summary is bounded to the 8 newest calls, 160
  characters of arguments and 240 characters of result per call, and 1600
  characters in total. Older calls are marked as omitted.
- `--debug-model` with `PRIVATE_AGENT_DEBUG_MODEL_PROMPT=<file>` appends every
  prompt the debug model receives, one JSON object per call. Use it to check
  the exact context, including the resumed tool-call summary.

## Models and providers

- Local runtimes: Ollama, LM Studio and llama.cpp, discovered from
  `models.endpoints`, `models.local_openai_compatible_endpoints` and the
  legacy `ollama_base_url(s)` (mirrored, never duplicated).
- Online providers: OpenAI-compatible endpoints with per-session consent,
  retries (`online_max_retries`), `provider_api_mode` (`chat`, `completions`,
  `responses`), and `raw_completions_enabled` for raw `/v1/completions`.
- Role routing: `chat`, `embedding`, `rerank` and `native` roles, so
  embedding and reranker models are filtered out of chat lists while staying
  available for retrieval and reranking.
- Capability probing with a cached TTL (`endpoint_probe_ttl_seconds`):
  tools, function calls, structured output, thinking, vision, audio and
  context window.
- `models.thinking_override` / `THINKING_OVERRIDE` force thinking commands on
  for providers that do not advertise thinking (see below).

## Chat input and completion

- Typing `/` opens a scrollable completion list in the input pane, capped at
  five rows.
- `↑`/`↓` move the highlight in the drawn top-to-bottom order (up toward the
  first entry, down toward the last).
- `Enter` fills the highlighted command into the input line; a following
  `Enter` submits the completed command. A command typed in full submits on
  the first `Enter`.
- `Tab` accepts the selected completion, cycles through the list on repeated
  presses, completes argument commands to their first argument, and never
  re-echoes the line.
- `Escape` closes the list without losing the typed line; `Ctrl+U` clears it.
- Typing `@` completes workspace files; `/add ` completes directories;
  `/skills `, `/thinking ` and `/effort ` complete arguments.
- During a turn the same pane accepts steering text, `/stop` cancels the turn,
  and `Ctrl+C` clears the draft before it stops the run.
- Disabled entries stay visible but struck through and dimmed; `Tab` skips
  them (see [Disabled commands UX](#disabled-commands-ux)).

## Tools

- Filesystem tools: read, list, search, edit and git inspection, all bounded
  to the workspace (`max_read_file_bytes`, `file_read_chunk_bytes`).
- Shell tool: explicit approval, timeout (`shell_command_timeout_seconds`) and
  sandbox isolation; risky programs need extra confirmation.
- Background processes: `start_background_process` starts an approved command
  in the same sandbox and returns at once. `get_background_process_status`,
  `list_background_processes` and `stop_background_process` inspect or stop it.
  Starts and stops use the same approval rules as shell commands, at most 8
  processes run at once, status shows only a bounded output tail, and each
  process stops when its run-time limit expires (configured shell timeout by
  default, at most 3600 seconds).
- Network and web tools: search (SearxNG or DuckDuckGo), page fetch with
  redirect and size caps, and download with executable/script extensions
  refused.
- Media tools: camera/microphone capture with size, pixel and duration caps;
  the media download tool searches and saves a selected result inside the
  workspace (see [tools/media-download.md](tools/media-download.md)).
- Memory, planning and RAG tools, plus repository-intelligence and agent
  metrics (`get_agent_metrics`), MCP servers with per-tool approval
  (`mcp.auto_approve_tools`) and hooks (`hooks.<name>.command`).
- Workspace searches (`search_workspace_files`, `search_workspace_text`,
  `search_workspace_symbols`) print the matches and then say why the list
  stopped: the per-call `limit`, the workspace scan byte budget, or the output
  character cap. A clipped list is never shown as a complete list.
- `read_local_file` ends with `[read_local_file: lines X-Y of N total]`, so a
  partial read is visible. `offset` and `limit` read a later window.
- Tool selection can be replaced with `tools.override_tool_list`; tools are
  registered in `AVAILABLE_TOOLS` from `src/tools`.

### Personal productivity tools

- `create_personal_todo`, `list_personal_todos`, `update_personal_todo` and
  `delete_personal_todo` keep a local todo list in SQLite, scoped to the
  session. A todo has a title, optional notes, an optional due date and the
  states `open` and `done`.
- `create_calendar_event`, `list_calendar_events`, `update_calendar_event` and
  `delete_calendar_event` keep local calendar events. Times use ISO 8601; a
  missing end is one hour after the start, and an end before the start is
  refused. These events do not sync with an external calendar.
- `draft_email` and `list_email_drafts` save drafts in SQLite and never send
  them. `send_email` sends one saved draft through the SMTP account in the
  environment; without that account it says so and keeps the draft. See
  [configuration.md](configuration.md#environment-variables).
- Personal changes ask for approval in `auto` mode. `send_email` and the two
  delete tools are approval-gated, and `send_email` also needs the turn's
  network consent. A failed send or a bad date returns the reason, and saved
  data stays intact.
- The tools appear in the `Personal` capability pack, which turns on when a
  turn mentions todo, calendar, event, meeting or email.

## Memory, sessions and context

- SQLite memory: conversations, episodes, learned items (review/expiry
  windows), tasks, skills, missions and provider records.
- Bounded context: `max_history_messages`, `max_context_tokens`,
  `max_tool_output_chars`, compaction at `context_compaction_threshold`
  keeping `context_keep_recent_messages` verbatim.
- Context engine (opt-in): profile-aware assembly (`auto`, `chat`, `coding`,
  `research`, `memory`) with a reserved output share and safety margin.
- Session resume and listing: `--resume [SESSION ID]`, `--list-sessions`,
  and a saved summary per session.

### Context window management and its limits

- The prompt budget is `max_context_tokens` (default 12000) minus the reserved
  output share and a safety margin.
- History stays bounded: `max_history_messages` caps the stored messages, each
  stored message is truncated to `MAX_CONTEXT_TOKENS * 4` characters, and
  tool output is capped by `max_tool_output_chars`.
- Compaction starts at `context_compaction_threshold` (default `0.8`) and keeps
  `context_keep_recent_messages` (default `6`) verbatim; the summary is limited
  to `context_summary_chars` (default `1500`).
- Conversation turns and tool calls are saved in SQLite by default, so a
  resumed session reloads them instead of keeping them only in memory.
- The resumed prompt gets a bounded tool-call summary: the 8 newest calls,
  160 characters of arguments and 240 characters of result per call, 1600
  characters in total. Clipped fields end with ` ...`; older calls are marked
  as omitted. Full rows stay in the `tool_calls` table for audit.
- What is not reloaded: the old prompt itself, in-memory RAG documents and
  full skill text. A resumed session rebuilds context from the database and
  the current workspace, so a long earlier turn is summarized, not replayed.
- KV-cache hints for local servers (`kv_cache_enabled`,
  `kv_cache_min_prefix_tokens`, `kv_cache_provider_hints`).

## RAG

- Local indexing with character, recursive, sentence, paragraph, token,
  markdown or semantic chunking, bounded by document, file and corpus caps.
- Retrieval with `similarity_results`, `relevance_threshold` and
  `rag_context_results`; citations are rendered in the transcript.
- Reranking modes `api`, `local` and `auto` with a local-candidate
  threshold, bounded candidate count, timeout, circuit breaker and a bounded
  result cache; a failure falls back to local cosine ordering.
- Optional repository-intelligence guidance (`include_coding_guidance`) and
  route selection that stays lazy.
- Documents-only answering (`rag_documents_only`) and automatic refresh
  (`auto_refresh_seconds`, `0` disables it).
- Benchmark retrieval quality on your own corpus with
  `scripts/benchmark_rag.py`.

## Missions, plans and steering

- `/mission` runs an agentic loop until the goal is verified complete, with
  its own SQLite mission record and typed step evidence (`test`, `file`,
  `url`, `manual`).
- `/plan` saves a todo checklist for the next task; `/tasks` inspects,
  approves, resumes, pauses or cancels plans.
- `/steer` (or plain text in the live input pane) steers a running turn or
  mission; `/stop` and `/pause` control it; `/resume` continues it.
- `/code` requires an approved coding plan before edits or commands run;
  code tasks execute in an isolated workspace with bounded tests. Tool rounds
  and total calls are bounded by `max_tool_iterations` and `max_tool_calls`
  (local runtimes always; online sessions only with consent).

## Permissions and sandbox

- Permission modes: `manual`, `auto` and `full` (`permission_mode`), plus
  `allow`/`deny` rules evaluated deny-first.
- Workspace boundary enforcement and `approved_extra_folders`.
- Network consent: `web_research_consent` (`ask`, `session`, `never`),
  `internet_check_*` probes, and `--sandbox-allow-network` for sandboxed
  commands.
- Sandbox isolation with `bwrap` on Linux, the macOS sandbox profile, and the
  documented fallback on Termux; CPU, memory, process and file-size limits
  for code tasks.

## UI and accessibility

- Full-screen surface with a ready header, conversation pane, input pane,
  live status ribbon and one `[Turn]` summary per turn.
- Status ribbon modes: live footer on a TTY, final-line ribbon otherwise,
  or disabled with `status_bar=False`.
- Accessible mode (`PRIVATE_AGENT_ACCESSIBLE=1`), `NO_COLOR`, AA contrast
  for the dark and light palettes, and the `--light` theme.
- Struck-through, dimmed disabled commands in completions and help.
- Details: [ui.md](ui.md) and [ui-architecture.md](ui-architecture.md).

## Headless JSON output

- `private-agent -p "<prompt>" --output json` writes events and the final
  `response` as JSON objects on stdout for scripts and CI; `--output text`
  stays the default.
- Every JSON object carries `schema_version: 1` (`ui/json_output.py`). Read
  it first and refuse a stream you do not understand; new keys are additive
  and keep the version, so the number changes only when an existing key
  changes meaning or is removed.
- Human startup and `[Turn]` ribbon lines can still be printed alongside, so
  a reader should parse the lines that begin with `{`.
- Events today: `session_start`/`session_resume`, `turn_started`,
  `iteration_finished`, `turn_finished`, the final `response`, and the bus
  events (such as tool results) written by the same module.

## Plugins

- `src/core/plugins.py` defines the contract only: `PluginManifest`,
  `PluginContext`, `ResourceBudget` and the `Plugin` lifecycle protocol.
  There is no discovery or code loading; hosts receive already constructed
  plugins.
- `src/core/plugin_host.py` provides `PluginHost`: explicit registration,
  config validation (`load`/`load_all`), lifecycle (`initialize`/
  `initialize_all`/`shutdown`/`shutdown_all`) with failure isolation, permission
  checks, resource-budget enforcement (`acquire_call`, `record_output`) and
  lifecycle hooks (`add_lifecycle_hook`). A failed plugin is marked `failed`
  and disabled while siblings continue.
- Sandbox knobs live in `PluginSandboxConfig` (filesystem/network/roots);
  the host never grants capabilities beyond a manifest's permissions.

## Operations

- Section-based user configuration (`~/.config/private_agent/private_config.conf`),
  legacy JSON migration, project `settings.json`/`settings.local.json`
  overrides, `PRIVATE_AGENT_CONFIG` and `--config`.
- `private-agent --doctor` diagnostics and `--list-sessions` inventory.
- Opt-in redacted JSONL debug logs (`PRIVATE_AGENT_DEBUG=1` or
  `logging.debug_enabled`), owner-only under
  `~/.config/private_agent/logs`.
- Hooks and MCP servers for local automation.
- Release automation from Conventional Commits (see [releasing.md](releasing.md)).

## Testing and release

- Unit and integration suites, PTY smoke tests that drive the shipped CLI
  through a pseudo-terminal, deep profiling and a performance gate.
- See [testing.md](testing.md) and [performance.md](performance.md).

## Disabled commands UX

- A disabled command offers no argument completions and cannot be inserted
  with `Tab`.
- The thinking commands (`/thinking`, `/effort`) stay visible in the
  input pane's completion list when disabled, rendered struck through and
  dimmed so users can see the capability exists but is unsupported; `Tab`
  skips over them without changing the typed text.
- All other disabled commands are excluded from slash suggestions, and help
  renders every disabled command struck through with the reason. Invoking one
  returns a clear disabled reason instead of running it.
- `THINKING_OVERRIDE` (`models.thinking_override`, or
  `agent.runtime.THINKING_OVERRIDE`) re-enables the thinking commands for a
  provider that does not advertise thinking support.
- Covered by `tests/unit/test_disabled_command_docs.py`,
  `tests/unit/test_completion.py`, `tests/unit/test_thinking_availability.py`
  and the PTY smoke test
  `tests/integration/test_prod_ui_pty_smoke.py::test_prod_ui_pty_disabled_command_completion_is_struck_through_and_tab_skipped`.

## Use cases

- Ask questions over local documents with citations, offline.
- Plan, apply and test a change in a repository workspace.
- Run a long investigation with memory, compaction and resumable sessions.
- Execute a verified mission while steering it mid-run.
- Compare local runtimes and models, and benchmark retrieval quality.
- Work on a machine with no network, approving one request at a time.

## Release automation

- Conventional Commits drive the next version (major/minor/patch), the
  `CHANGELOG.md` section and the release notes.
- CD builds and verifies the distributions plus a standalone executable for
  Linux and macOS (`scripts/build_binary.py`, PyInstaller one-file), publishes
  the `vX.Y.Z` GitHub Release with notes, the binaries, an asset manifest and
  `SHA256SUMS.txt`, then commits the version metadata back to `main`.
- Manual dispatch and explicit `vX.Y.Z` tags are supported for hotfixes and
  retries. See [releasing.md](releasing.md).
- The release plan, changelog and version bump can be reproduced locally with
  `scripts/release_plan.py`, `scripts/generate_changelog.py` and
  `scripts/bump_version.py`.

## Recent Runtime & UX Refinements

- **Pre-Confirmation Embedding & Reranker Selection**: Multiple embedding/reranker models are selected immediately after `provider` → `model` selection so `Configuration Complete — Ready for Chat` reflects the final choices.
- **Agent Metrics & Bounded Tool Limits**: Best-effort tool and turn events are recorded to the shared `AgentMetrics` table and exposed through `get_agent_metrics`; local runtimes use the configured caps while online sessions use them only with consent.
- **Typed Mission Evidence**: Mission steps require typed evidence (`test`, `file`, `url`, `manual`) before completion, while legacy free-text evidence still loads.
- **Agent Behaviour Eval Suite**: `tests/agent_eval/` and `scripts/agent_eval.py` cover mission guards, evidence checks, tool limits and metrics recording offline.
- **P7 Turn-Loop Split**: Prompting, retrieval, the tool loop, code-task handling and turn commands now live in dedicated `session_*` helpers, with limits in `session/turn_limits.py`.
- **Dynamic `chat` / `rag` / `agentic` Modes**: Mode reflects whether a RAG KB is active (`rag` vs `chat`) and elevates to `agentic` during mission-based turn loops.
- **Real-Time Status Ribbon & Responsive Folding**: Grouped `│` layout with high-contrast `● READY` / `▸ BUSY` status pill, `think:off(none)` / `think:on(<effort>)`, live `tools:<N>`, and automatic 1-line (wide) / 2-line (medium) / compact 1-line (narrow `<80` cols) folding.
- **Input, History & `/effort` Cycling**: Up/Down arrows cycle `InMemoryHistory` when completions are closed (`Shift+Up/Down`, `PgUp/PgDn`, `Home/End` scroll); repeated `Tab` on `/effort` cycles `low → medium → high → low` with provider-unsupported efforts struck through, and `Enter` submits completed values directly.
- **Mid-Turn `/expand` & Safe Copy/Paste**: `/expand` and `/last [N]` display full uncompacted tool results immediately even mid-turn; `Ctrl+Shift+C`/`Ctrl+Shift+V` and bracketed pastes (`ESC[?2004h`) never trigger `KeyboardInterrupt` or `/stop`.
- **Maintenance, `/tasks` & Unified Prompts**: `/maintenance` supports `sessions`, `sql list`, `sql status`, and `sql delete <ID|session>` with the same `rich.table.Table` layout as episodic memory; `/tasks` shares the unified header/table layout; all runtime confirmations use `ui.console.confirm_prompt_text`.
