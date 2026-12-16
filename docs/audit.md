# Repository Audit

Findings from the last full pass over performance and memory, security, UI and
code quality, with the fixes applied and the remaining follow-ups.

## Performance & Memory

- **High** The agent runtime was split into `agent/provider_selection.py`,
  `agent/turn_executor.py` and `agent/command_dispatch.py`, with session
  helpers under `agent/session/`; P7 split the turn loop into `session_prompting.py`,
  `session_retrieval.py`, `session_turn_loop.py`, `session_code_task.py`,
  `session_turn_commands.py` and `session/turn_limits.py`, and best-effort agent
  metrics live in `agent/agent_metrics.py`. `agent/runtime.py` remains the
  orchestrator and stays within the module size guardrail. C11 complete: the
  `runtime.__dict__` copy and `install_lazy_globals` are gone; only five
  media/RAG lazy proxies remain
  (`LOCAL_MEDIA_TOOL_NAMES`, `approve_local_capture`, `clear_captured_images`,
  `_append_captured_images_from_tool_results`, `_local_image_input_error`), and
  `ruff --select F821 --ignore-noqa src/agent` is clean. None of the agent
  modules now carries an `F821` file-level waiver; `F401` stays because those
  modules are re-export facades.
- **High** Context history is hard-capped to `MAX_HISTORY_MESSAGES` and stored
  messages are truncated to `MAX_CONTEXT_TOKENS * 4` chars.
- **Medium** Heavy optional imports (RAG, media, skills, learning) are lazy, so
  the core import stays inside the 1.5 s CI budget
  (`scripts/check_import_budget.py`).
- **Medium** Repository indexing uses a bounded thread pool on free-threaded
  Python 3.14 and capped process-pool parsing on GIL builds for 8+ files
  (`src/repository_intelligence/indexer.py`).
- **Medium** Targeted performance benchmarks (startup import, RAG refresh,
  scroll render, completion, calculator/tool evaluation, sandbox path
  validation, keystroke latency, repaint, plus adaptive-power and
  responsive-ribbon reference measurements) run in CI and compare against
  `scripts/perf_baseline.json` (`scripts/perf_check.py --check`, weekly
  `.github/workflows/perf.yml`).
- **Medium** The debug route (`--debug-model`) now has an end-to-end memory
  baseline in `scripts/memory_baseline.json`, measured from real headless CLI
  runs with peak RSS, `tracemalloc` heap and interpreter counts. Startup
  SQLite/state reads, file-context loading, capability probes and RAG
  signature checks run off the event loop.
- **Low** Startup is still dominated by `langchain_core` and `ollama`; further
  gains require dependency-level work.

Recorded numbers and the rules for updating a baseline:
[performance.md](performance.md).

## Security

- **Medium** Shell execution requires explicit approval and runs through the
  sandbox (`src/tools/shell.py`).
- **Medium** Filesystem git inspection uses a bounded subprocess with timeout
  (`src/tools/filesystem.py`).
- **Medium** Downloads reject executable/script extensions and stay inside the
  workspace (`src/tools/web.py`).
- **Low** No path-traversal bypass found in the audited filesystem helpers;
  workspace boundaries are enforced.
- **Low** Secrets are not stored in the repository; configuration reads keys
  from environment variables (`api_key_env`, `auth_header_env`).
- **Low** Platform-specific package-manager mappings in
  `src/platform_support.py` derive from `/etc/os-release`; they remain
  distro-aware by design.

Disclosure process and the security model: [../SECURITY.md](../SECURITY.md).

## UI / Accessibility

- **Medium** Accessible mode is supported via `PRIVATE_AGENT_ACCESSIBLE=1` and
  `NO_COLOR=1`.
- **Low** The live status bar provides real-time updates (`ui/status_bar.py`,
  `ui/ribbon.py`, `ui/state.py`).
- **Low** The developer-only UI self-check lives outside the shipped package:
  `python scripts/ui_check.py` (the `--ui-check` flag was removed).
- **Low** Disabled-command UX is locked by tests: thinking commands stay
  visible and struck through, Tab skips them, other disabled commands are
  omitted from suggestions.
- **Low** The full-screen surface reads keys in cbreak mode inside the input
  pane, so the alternate screen is never handed off on submit or `Ctrl+C`.
- **Low** PTY smoke coverage drives the shipped CLI through a real terminal:
  layout at 80/100/160 columns, width/height resizes, the real configuration
  flow, transcript reflow after tool output, disabled-command strikethrough and
  Tab-skip, plus menus and live input.

UI surface and ownership: [ui.md](ui.md), [ui-architecture.md](ui-architecture.md).

## UI consistency

Reviewed the terminal UI surfaces: startup banner, command help/completion, chat
transcript, status overlay, tool output panels, doctor output, and JSON event
output.

- Shared chat rendering uses one `ChatTranscript` helper with incremental
  writes, avoiding full-screen redraws.
- The status overlay has a single empty state (`Thinking...`), clamps context
  usage to 0-100%, and the ribbon owns the turn summary line.
- Tool result panels consistently use red for errors and blue for successful
  output.
- Command help groups are de-duplicated before printing.
- Disabled commands are handled consistently: thinking commands stay visible in
  the completion list, struck through and dimmed, with argument completion
  suppressed and Tab skipping them; every other disabled command is omitted
  from slash suggestions, and help strikes it through with the reason.
- Startup output and the JSON event writer share the same model/permission
  ribbon values, and every JSON event line carries a `schema_version` so a
  headless reader can refuse a stream it does not understand.

Fixes applied:

- Removed the duplicate `[Generation]`/`[Completed]`/`[Latency]` lines; one
  `[Turn]` summary per turn, with the ribbon last in non-TTY mode.
- Locked the overlay empty state and one-ribbon-per-turn behaviour with
  regression tests.
- Added PTY smoke coverage for disabled-command strikethrough and Tab-skip
  behavior.

Guard tests: `tests/unit/test_ui_boundaries.py`, `tests/unit/test_status.py`,
`tests/unit/test_thinking_availability.py`, and
`tests/integration/test_prod_ui_pty_smoke.py`.

## Debug and verbose logging

- Debug logging is opt-in via `DEBUG_LOG_ENABLED` (config
  `logging.debug_enabled`, environment `PRIVATE_AGENT_DEBUG`, flag
  `--debug-log`) and writes owner-only JSONL files under
  `~/.config/private_agent/logs`.
- The log directory and files are created with mode `0700`/`0600`; writing
  through a symbolic link is refused.
- Each run gets a `private-agent-<timestamp>-<pid>-<run-id>.log` file.
- Sensitive fields such as API keys, tokens, prompts, arguments, raw content,
  and credentials are redacted or omitted by `run_logging._safe_field_value`.
- Console output is logged as a character count rather than full text to avoid
  leaking conversation content.
- Verbose startup prints diagnostics to the terminal; debug mode records run
  metadata to the log file.
- No product behavior changed; logging is covered by
  `tests/unit/test_config.py` and the source-hygiene tests.

## Code Quality

- **Low** Ruff lint and format checks pass, and both run with mypy in
  pre-commit (`.pre-commit-config.yaml`); the full hook chain passes.
- **Low** The full test suite passes: 2059 passed, 17 skipped, 0 failed.
- **Low** MyPy is blocking for every module in `[tool.mypy] files`, which
  covers all of `src`, and runs in CI without `continue-on-error`; the
  `psutil` annotation relies on the `types-psutil` stub declared in the dev
  extras.
- **Low** Module size guardrails are updated for the split runtime modules.
- **Low** The import budget gate fails on a near-doubling startup regression,
  using the median of five runs.

## Documentation and configuration pass

- **Medium** The configuration guide now matches the shipped section-based
  `private_config.conf` format: file locations, INI syntax, project JSON
  overrides, every section and default, endpoint fields and validation rules.
  It previously described a JSON-only user file, which no longer matched the
  loader after the v0.4.3 migration.
- **Fixed** `private-agent --doctor` now validates the user file with the same
  parser as the loader. A valid section-based `.conf` passes, a malformed
  `.conf` reports an INI error instead of a JSON error, and
  `--doctor --dry-run` renders the proposal in the configured format.
- **Low** `README.md`, `AGENTS.md`, `installation.md`, `features.md`,
  `testing.md`, `performance.md`, `ui.md`, `releasing.md` and the optimization
  guide were updated for the new config path, the 2.4 GB test limit, the 20%
  performance-gate allowance and the current benchmark set.

## Fixed During Audit

- Packaging: added `platform_support` to `py-modules`.
- Lazy imports and compatibility wrappers restored monkeypatch targets.
- Context compaction fallback and memory caps.
- Deep profiling coverage for RAG chunking, calculator AST evaluation, sandbox
  path validation and shell-risk evaluation.
- Reranker-only and embedding models are filtered from local chat model lists
  while remaining available for reranking and retrieval.
- Completion list navigation order, `Enter` autofill of the highlighted command.
- Headless JSON output (`--output json`) now reports the assistant response
  instead of an empty string.
- Debug model prompts keep their `[debug model]` label instead of letting Rich
  consume it as markup.

## Follow-ups

Developer view:

- Keep blocking MyPy over all of `src` and annotate new modules as they are
  added instead of narrowing the check.
- Extended deep profiling to code-task paths (slugging, ignore rules, project
  file walking); deterministic metrics in `tests/unit/deep_profiling_baseline.json`.
- Added structured debug events around tool execution and model selection
  (`providers.local_runtime_selected`, `providers.online_model_selected`,
  `providers.model_routed_for_tools`, `tool.started`, `tool.completed`,
  `tool.failed`) without logging secrets or full prompts.
- Kept release automation covered by focused tests for changelog grouping and
  recovery paths (`tests/unit/test_release_plan.py`).
- Added a lightweight import-time regression for optional RAG/media extras
  (`tests/unit/test_optional_imports.py`).
- Extend the PTY smoke run to completion-list navigation and `Enter` autofill
  through a real terminal.

End-user view:

- Keep command help and slash commands consistent and discoverable, including
  the struck-through disabled-command states.
- Surface clear loading, empty, and error states in the terminal UI. (Completed via the p-series state rollout: shared helpers in `src/ui/states.py` and `src/ui/progress.py`, applied to chat transcript, pickers, status views, menus, and the reduced-motion spinner path.)
- Preserve fast incremental rendering for long chats, and keep the status
  ribbon accurate in both footer modes.
- Show model roles (chat, embedding, rerank) clearly during local runtime
  selection so reranker-only models are not mistaken for chat models.
- Broader visual polish of long help output, a shared progress-bar style,
  and reduced motion in animated status surfaces.
  across all status surfaces.
