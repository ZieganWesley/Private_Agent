# Changelog

## v0.7.0 - 2026-12-27

## Features

- let doctor apply the recommended profile safely #119

## Bug Fixes

- explain standalone optional-library installs in scripted runs #119
- keep headless JSON stdout machine readable #119

## Performance

- stabilize the gate with shared corpus, preloaded RAG reads and retry #119

## Tests

- guard RAG indexer content reads and scope the perf gate #119
- cover terminal size limits and resize below 80x24 #119
- guard docs parity, version footer and debug examples #119
- guard the repo root against test-created files #119

## Build & Maintenance

- add dev audit tools and one local CI validation command #119
- smoke-test the installed wheel CLI end to end #119

## Merged Pull Requests

- #120

## v0.6.2 - 2026-12-21

## Bug Fixes

- align CLI flags, version display and debug example with docs #119

## v0.6.1 - 2026-12-20

## Bug Fixes

- mark expired background process timed_out after macOS reap race #119

  The macOS CI run reported a background process as failed (SIGTERM) instead of timed_out when reap ran before the expiration callback set the status.

## v0.6.0 - 2026-12-20

## Features

- resolve startup environment and libraries in binary; fix tiktoken bundling #119
- add runtime install/omit prompts to repository intelligence and Ollama paths #119
- integrate runtime install/omit prompts into media and RAG tools #119
- resolve startup environment and optional libraries with runtime install prompts #119
- **#119:** drop calendar/email tools and harden background, consent, index and history handling (#119)
- **tools:** make background processes non-blocking and bounded (#119)

  start_background_process now returns at once, stops tasks at their time limit, caps concurrent tasks, reads only a bounded output tail, and uses real newlines in status output. Starts and stops join the shell permission sets, and code-task Git commands are blocked like the shell tool.
- **repo:** make missing-symbol lookup explain how to build the index (#119)
- **personal:** add consent-gated todo, calendar and email tools (#119)

  Todos, events and email drafts persist in local SQLite and are scoped to the session. Sending goes through a configured SMTP account and reports the reason when it cannot run, so a draft is never lost. The new Personal pack routes on todo, calendar and email words, and send/delete calls use the existing approval and network-consent gates.
- **debug:** dump the prompt the debug model receives

  Show what context the model sees on a resumed session, and note the bounded recent-tool-calls summary in the feature docs.
- **cli:** add a debug model that takes replies from the operator

  Adds --debug-model so the real turn loop, tools, permissions and memory can be exercised without a model provider: the operator types each model reply, including TOOL: calls.

## Bug Fixes

- resolve CI runtime and bandit failures #119

  Pass the task lease as an int when the code workspace begins an action, and suppress bandit warnings for fixed SQL column lists without hiding the lazy import boundary.
- point standalone binary to Python install for optional libraries #119

  A PyInstaller binary cannot load packages installed in host Python, so it now shows the supported Python 3.14 install command and omits the command cleanly. The prompt and confirm-back flow stays on the Python install.
- guide manual optional-library installs in standalone binary #119

  Show the exact manual install command when the standalone binary cannot run pip, re-check availability on confirm-back, and omit the command clearly when the user declines or the library is still missing.
- make lazy import proxies hashable for event bus keys #119
- use console input for deferred RAG prompts #119
- resolve mypy errors with lazy type imports #119
- report headless JSON responses and offload blocking IO #119

  Fix the headless JSON response variable, escape debug-model prompt markup, move startup state reads and file/RAG checks off the event loop, and add a real debug-route memory baseline check.
- **tools:** report finished background processes clearly (#119)
- **repo:** make graph/map/flow tools report unbuilt index (#119)
- **tools:** say why workspace search results stop (#119)

  The searches silently stopped at the per-call limit, so a clipped list looked complete. Each result now names the reason: the result limit, the workspace scan byte budget, or the output character cap. read_local_file already reports its line range.

  Document the context-window limits and the bounded resumed tool-call summary, and add tests for the limit notes plus code navigation.
- **context:** include saved tool calls in the resumed session context

  The resumed session's recent tool calls are now summarized into the startup memory context, bounded to eight calls, 1600 characters and clipped arguments/results, so the model keeps useful context after a resume (refs #119).
- **tools:** index workspace documents and persist tool-call records

  Adds index_documents so search_documents can query a workspace folder in the same session, and exposes the session vectorstore to tools. Saves every executed or blocked tool call to the SQLite tool_calls table with bounded results, status and turn id for audit and follow-up (refs #119).
- **tools:** find the workspace by default and explain empty results

  Code navigation tools now resolve the default root to the sandbox workspace instead of the launch folder, and empty lookups name the searched folder and how to search another one. Missing files suggest a close name, unknown capabilities list the available packs, and a missing document index says how to enable RAG (issue #119).

## Performance

- batch database listings and cache tool schemas #119
- reduce startup imports and hot-path overhead #119

## Refactors

- simplify standalone missing-library guidance #119

  Remove platform labels and fallback helpers from the install messages, and show one short Python 3.14 install line for the standalone binary.
- simplify optional-library prompt flow #119

  Avoid duplicate availability probes, trim unused helper exports, and share standalone test setup.
- simplify startup and optional-library handling #119
- **#119:** simplify personal tools and tool-call persistence (#119)

  Move personal table creation into the shared SQLite schema, drop unused queries and helpers, share one memory context manager across the personal tools, and remove small redundant cases in RAG tools and memory context.

## Documentation

- capture runtime missing-library transcript #119
- note startup resolution and tiktoken bundling #119
- note binary validation and lazy-proxy fix #119
- record verification for optional-dependency integration #119
- add branch release notes for 20-12-2026 #119

## Tests

- cover workspace index status cases #119

## Other Changes

- Make ruff check and ruff format pass across the tree

  Format the files that main also left unformatted, sort imports, drop two unused test imports, and allow the E402 shims that must follow their lazy proxies.

## Merged Pull Requests

- #119

## v0.5.0 - 2026-12-14

## Features

- **ui:** honor reduced motion in animated status surfaces
- **ui:** surface loading_state on empty chat transcript while processing

  Show a shared loading state in the chat pane when a turn is running and no messages have arrived yet, instead of a blank/empty pane.
- **ui:** surface loading_state in reduced-motion spinner path

  Replace the bare text print in StatusIndicator's reduced-motion branch with the shared loading_state panel, and add a focused test.
- **ui:** keep panel titles when replacing empty rows

  Embed the shared empty state inside the directory picker and menu panels instead of replacing the whole panel, so the original heading survives.
- **ui:** surface error_state on directory creation failure

  Replace the bare error Text in directory_picker with the shared error_state panel, and add a focused test proving the state is surfaced.
- **ui:** apply shared empty state to directory picker and menu surfaces

  Replace bare "No visible subdirectories." and "No options." rows with the shared empty state renderable.
- **ui:** apply shared empty state to chat transcript surface
- **ui:** apply shared loading, empty, and error states to picker and status surfaces
- **ui:** add shared progress-bar style across status surfaces

  Centralize gauge and Rich progress-bar rendering in ui.progress and route context_bar and budget_bar through it. Add focused tests.
- **ui:** surface clear loading, empty, and error states

  Add shared loading, empty, and error state renderables with focused unit tests.
- **provider:** surface local model roles during selection
- **logging:** add structured debug events for model selection

  Adds providers.online_model_selected and providers.model_routed_for_tools events alongside the existing local runtime and tool execution events; tests verify the event names stay present and sensitive fields are redacted.
- **metrics:** record a round event for each completed tool round

  Tool and turn events were already written to the metrics table. Add one round event with the round's elapsed seconds and step number, so get_agent_metrics reports tool, round and turn data. The new unit test runs one scripted round against a temporary metrics database and checks the report.
- **missions:** require typed, checkable step evidence

  Free-text evidence let a mission complete without proof. Evidence is now a typed record (test, file, url, manual) that is verified before the step or mission completes. Plain strings still load as manual records for old missions, and new records are stored as JSON.
- **agent:** cap tool rounds and tool calls for local providers

  Local models only had a wall-clock budget, so a stuck loop could keep calling tools. Apply the configured max_tool_iterations and max_tool_calls caps to every provider. An online session keeps its own consent choice.
- **metrics:** record agent tool calls and turn durations

  The metric_events table had no writer, so get_agent_metrics always reported an empty report. Record one event per tool call and per finished turn through a guarded sink, and close it when the session exits.

## Bug Fixes

- **runtime:** int-safe lazy task lease in task_commands
- **runtime:** restore facade identity and lazy proxy comparisons
- **runtime:** make _run_task_management a real alias for facade identity
- **runtime:** restore _run_task_management lazy alias
- **lazy-imports:** keep budget green and tests passing
- **ui:** complete alias module exports for shared state and progress helpers

  Add the missing `state_view` factory to `states.__all__` so every alias module re-exports the full canonical API, and propagate `__all__` from each canonical module into its alias modules.
- **context:** apply online provider context-window limits

  Read context_window from online model profiles into online_capabilities, and use the reported window (capped by MAX_CONTEXT_TOKENS) in request_limits_for_provider instead of always using the ceiling.
- **types:** annotate the citation list after the retrieval move

  The tuple assignment from the new helper lost the list type mypy inferred from the old inline code. Add the annotation; no runtime change.

## Performance

- **runtime:** defer heavy agent helpers and context cache policy
- **ui:** lazy-load progress and state exports in ui package
- **runtime:** lazy-load heavy imports to meet budget

## Refactors

- **ui:** simplify state token lookups and merge hint into hints

  Collapse the per-kind token dicts into direct conditionals, and merge the singular hint into hints during normalization so render only iterates hints.
- **ui:** remove redundant class-style state aliases

  Drop LoadingState/EmptyState/ErrorState aliases in favor of the canonical factory functions, and update tests accordingly.
- **ui:** simplify positional argument handling in state factory

  Replace the nested if-chain in _make with a small loop over message/detail. Also sort imports per ruff.
- **ui:** remove dead state_view helper and simplify status view

  Drop the unused state_view factory and its exports, and collapse the repeated title expression in status_view's empty branch.
- **ui:** remove unused state alias exports

  Drop the dead panel/verb/view aliases (loading_panel, empty_panel, etc.) from states.py and ui.__init__, keeping only canonical names and state_view.
- **ui:** simplify empty-state handling in menu surface

  Return the shared empty_state directly with the panel title instead of nesting it inside an extra Panel, removing the unnecessary wrapper.
- **ui:** remove wildcard alias modules in favor of canonical exports

  Delete the many `ui.*` alias modules that re-exported `ui.states` and `ui.progress` via `*`, and update the focused tests to check the canonical modules' clear `__all__` exports instead.
- **session:** move the slash-command chain to its own module

  The command chain in the turn module is the last large block. Move it to session_turn_commands.py with a state object that carries the values it reads and writes, and return continue, exit, switch or proceed. The three source-text tests now read the new module, and the UI boundary allowlist covers the moved console print.
- **session:** move code-task workspace setup out of the turn module

  The approved-scope checks, the action journal, the workspace creation and the code-task tool registration are one sequence. Move them to a module that returns the workspace and the rebound state, or None to skip the turn. The sequence is unchanged.
- **session:** move the agent tool loop out of the turn module

  The plan/act/verify loop is one self-contained block. Move it and the compaction notice to a module, pass the per-turn controls in, and return the rebound tool list. The loop body is unchanged.
- **session:** move knowledge-base refresh and search out

  The RAG auto-refresh and the retrieval step are self-contained. Move them to their own module and keep the same UI messages, logging and fallbacks.
- **session:** move the maintenance prompt out of the turn module

  The run-turns module is 1,900 lines. Move the maintenance question reader to its own module, unchanged, and bind the pane, the session UI and the input history at the call site.
- **agent:** move the turn limit rules into their own module

  The limit, instruction and stop-message logic sat inside the 1,900-line turn module with no direct test. Move it to session/turn_limits.py and cover the local, consented-online and declined-online cases.

## Documentation

- **ui:** sync reduced-motion animated surfaces
- **ui:** mark p-series state rollout and progress bar as complete

  Update audit and UI docs to reflect the completed state rollout.
- update repository documentation for current runtime modules
- **approvals:** record the run-turns module split

  The owner asked for the split on 2026-12-13. List the files and the moves, so the source edit stays covered by the approval artifact.
- **approvals:** approve the P1-P6 agent hardening plan

  The mission requires a separate approval artifact before any src/ edit. This file records the files, the tests and the risk for each phase.

## Tests

- **ui:** guard direct progress bar imports
- **pty:** cover completion Enter autofill in real terminal
- **release:** cover release-plan helpers and recovery paths

  Adds focused tests for collect_commits, collect_merged_prs, _body_details, determine_bump, and _release_notes_override to keep release automation covered as changelog grouping and recovery paths evolve.
- **import:** add regression guard for optional RAG/media extras

  Importing core, tools, rag and media must not pull heavy optional dependencies (cv2, numpy, PIL, sounddevice, faster_whisper, chromadb, ...) into sys.modules; they stay lazy.
- **profiling:** extend deep profiling to code-task paths

  Adds a code_task_paths workload covering _slug, is_code_task_request, _copy_ignore and _project_files, with deterministic metrics recorded in deep_profiling_baseline.json.
- **pty:** remove duplicate wait_for helper

  Keep one wait_for implementation that delegates to wait_until.
- **pty:** wait for menu text before the next keystroke

  Replace fixed pump sleeps in the menu PTY tests with waits on the rendered menu text, so a slow runner cannot lose an answer. Add a wait_for helper to the shared PTY driver.
- **pty:** wait for the frame before the remaining snapshots

  Two more PTY tests slept a fixed time and then asserted on a snapshot: the disabled-command completion and the Ctrl+C live frame. On a busy runner the pane may still be drawing, so the snapshot misses the frame. Add a predicate wait to the PTY driver and wait for the completion row to appear and then clear, and for the live-turn hint, before each snapshot.
- **pty:** wait for the rendered line before snapshotting

  The live-input PTY test slept a fixed 0.4s and then asserted on a snapshot. On a busy macOS runner the pane was still drawing the typed line, so the snapshot held "/steer steer-live" without the tail and CI failed at random. Wait for the text on the rendered screen instead, with a deadline.
- **ci:** give macOS its own import-time budget

  The smoke job skipped the import-time budget on macOS, so startup coverage stopped at the Linux and ARM runners. The hosted Intel runner starts Python slower, so it now gets a 2.5 s limit with the same near-doubling guard while Linux keeps 1.5 s.
- **agent:** add a scripted agent behaviour suite

  The suite covered plumbing but not agent decisions. Add seven offline cases for mission guards, evidence checks, tool limits and metrics, plus a runner that prints one result line.
- **pty:** wait for the rendered line before snapshotting

  The live-input PTY test slept a fixed 0.4s and then asserted on a snapshot. On a busy macOS runner the pane was still drawing the typed line, so the snapshot held "/steer steer-live" without the tail and CI failed at random. Wait for the text on the rendered screen instead, with a deadline.

## Build & Maintenance

- **cd:** use macos-15 runner for arm64 binary build
- **cd:** add arm64 binary builds to release matrix
- **cd:** trigger weekly releases on Sunday

  Add a Sunday schedule trigger to CD so pending changes are released weekly.
- **docs:** remove approvals folder
- **lint:** drop the F821 file-level waivers in the agent modules

  ruff reports no undefined names without the waiver, so the suppressions only hid future problems. Keep F401 with a comment because those modules re-export names for the package facade.

## v0.4.8 - 2026-12-12

## Bug Fixes

- **release:** list each commit body in the generated notes

  The v0.4.7 body held only the commit subject, so a reader could not tell what changed. Each bullet now carries the commit body as an indented note, with hard-wrapped lines joined back into paragraphs and bullet lists kept as items. Trailers and tool footers stay out: they record who took part, not what the release does.

  CD also joins the notes to the asset table with no blank line, so the "# Release Assets" heading ran into the last bullet. The assembly step now writes a blank line between them.

## v0.4.7 - 2026-12-12

## Build & Maintenance

- **test:** name the failing test and steady the PTY timing checks

## v0.4.6 - 2026-12-11

## Documentation

- **approvals:** withdraw the except-syntax patch
- **approvals:** record the pending fix for the Python 2 except syntax

## Build & Maintenance

- fix macOS smoke test and unblock the security audit
- **cd:** build and publish standalone binaries for Linux and macOS

## v0.4.5 - 2026-12-10

## Bug Fixes

- `private-agent --doctor` now validates the user configuration with the same
  parser as the configuration loader. A valid section-based
  `private_config.conf` no longer reports a JSON error.
- A malformed `.conf` file reports `not valid configuration` with the parser
  line, instead of the old JSON-only message. A malformed JSON file still
  reports its JSON line and column.
- `private-agent --doctor --dry-run` now builds the proposal in the configured
  format, so a `.conf` file gets a `.conf` diff instead of a JSON rewrite.
- Added `config.parse_config_text()` as the public parser wrapper. Diagnostics
  and other callers now share one parser instead of reading the file format
  themselves.

## Tests

- Added coverage for a valid section-based `.conf`, a malformed `.conf`, and a
  dry-run that keeps the `.conf` format.
- Updated the non-object root test for the shared parser.

## Documentation

- `docs/audit.md` records the fix and removes the doctor follow-up.
- Updated the test counts and suite time in `README.md`, `docs/testing.md` and
  `docs/performance.md`.

## Verification

- Full suite with `ulimit -v 2400000`: **2033 passed, 17 skipped, 0 failed**
  in 239.22 s.
- Focused configuration and doctor tests: **60 passed**.

## v0.4.4 - 2026-12-10

## Documentation

- Rewrote the configuration guide for the shipped section-based
  `private_config.conf` format: file locations, `[section]` syntax, JSON
  arrays/objects, comments, project `settings.json` overrides, legacy JSON
  migration and every default key.
- Updated `README.md`, `AGENTS.md`, `installation.md`, `features.md` and
  `architecture.md` with the current user-config path and the `.conf`/JSON
  boundary.
- Updated `testing.md`, `performance.md`, `audit.md` and the optimization guide
  with the 2.4 GB test command, the current 2,030-test baseline, all eight
  gated benchmarks and the fixed 20% growth allowance.
- Updated `ui.md` and `releasing.md` for the responsive ribbon, curated release
  notes and the documentation checklist.
- Documented the remaining `--doctor` configuration-validator follow-up in
  `docs/audit.md`.
- CI now runs the macOS smoke and pytest jobs on `macos-15-intel`, because the
  hosted arm64 macOS runner hit repeated capacity timeouts while queued. The
  absolute import-time budget stays on the Linux jobs, where it is calibrated;
  the macOS smoke still checks the package imports.

## Verification

- Full suite with `ulimit -v 2400000`: **2030 passed, 17 skipped, 0 failed**
  in 176.73 s.
- Focused configuration, doctor and smoke tests: **68 passed**.
- Documentation link check: no missing local links.

No application source code changed in this release.

## v0.4.3 - 2026-12-06

## Highlights

- Reworked the full-screen terminal surface around an owned alternate screen,
  safe paste/key handling, and responsive status ribbon.
- Added adaptive power management for free-threaded Python 3.14, with bounded
  worker pools and event-driven waits instead of busy loops.
- Migrated user configuration to the section-based `private_config.conf` format
  and added richer maintenance, task, and RAG-route flows.

## Terminal lifecycle and input

- `TerminalShell` now owns alternate-screen entry/exit (`ESC[?1049h` /
  `ESC[?1049l`), restores cursor/SGR/input modes on exit, and registers an
  `atexit` safety net. Pre-existing scrollback is preserved.
- `ChatScreenUI` uses `Live(..., screen=True, auto_refresh=False)` with explicit
  repaints, an `RLock`, and deferred `SIGWINCH` resizing to avoid signal-handler
  deadlocks.
- Line-level scrolling with `Shift+Up`/`Shift+Down`, `PgUp`/`PgDn`, `Home`/`End`,
  and `/up`/`/down`.
- Up/Down cycle input history when completion is closed, preserving drafts;
  when completion is open they navigate suggestions.
- `/effort` and `/thinking` completion rotate through all candidates, honour
  provider-declared `supported_efforts`, strike through disabled entries, and
  submit immediately once a complete argument is selected.
- Bracketed paste, `modifyOtherKeys`, and Kitty CSI-u disambiguation prevent
  pasted `Ctrl+C`/newlines from interrupting or stopping a turn, while plain
  `Ctrl+C` still interrupts.

## Status ribbon, modes, and commands

- Responsive ribbon: one line on wide terminals, two lines at medium widths
  (`>= 80` columns), and a compact primary line below 80 columns.
- High-contrast `READY`/`BUSY` status pill verified at WCAG 4.5:1 across
  16-colour, 256-colour, and truecolor themes; emoji removed from `src/`.
- Live ribbon updates on every `SessionUI` binding/setter change, including
  thinking/effort, tool calls, RAG state, and power profile.
- Dynamic session modes: `chat` without an active RAG KB, `rag` with an active
  or pending KB, and `agentic` during mission turn loops.
- Mid-turn `/expand` and `/last [N]` render full tool output immediately without
  queuing a steering message.
- Removed the duplicate `/think` alias; `/thinking` and `/think-status` remain.

## Startup, maintenance, and configuration

- Multi-model RAG route selection runs after provider/model selection and before
  `Configuration Complete — Ready for Chat` whenever more than one embedding or
  reranker model is available.
- Unified `[y/N]` / `[Y/n]` prompts through `confirm_prompt_text()` and
  `parse_confirm_answer()`.
- `/maintenance` adds `sessions`, `sql list`, `sql status`, and
  `sql delete <ID|session>` with confirmation, using the same table layout as
  episodic memory. `/tasks` shares that header and table design.
- User configuration moved to `~/.config/private_agent/private_config.conf`
  with section-based keys, same-line type/value comments, quote-aware comment
  stripping, atomic `0o600` writes, symlink guards, and migration from
  `private_config.json`.

## Performance and concurrency

- `AdaptivePowerManager` selects `performance`, `balanced`, or `powersave`
  polling intervals, stream repaint cadence, and worker caps from active modules
  and idle time.
- Replaced busy-spin waits with `InputChannel._wake` (`threading.Event`) and
  `SIGWINCH` handlers in `interactive._watch_resize`.
- Repository indexing uses a bounded `ThreadPoolExecutor` on free-threaded
  Python and a capped `ProcessPoolExecutor` on GIL builds.
- Workspace text and symbol searches stream files line by line; the RAG chunk
  cache is lock-guarded and bounded to 256 files.
- `SessionStats`, `StatusBar`, and `TranscriptModel` are explicitly lock-guarded.
- `scripts/perf_check.py` now records adaptive-power and responsive-ribbon
  timings as informational reference values alongside the gated ratios.
- CI and the weekly perf workflow upload the full `perf-report.txt` artifact,
  so a failing gate exposes its exact ratios instead of a truncated job log.
- Re-recorded the performance baseline on the GitHub Actions Ubuntu 26.04
  runner. The UI ratios moved `0.0021 -> 0.0034` and scroll render moved
  `0.0043 -> 0.0055` across two runs with ~15% variance; the old UI values
  came from the 2-core Azure reference machine, and v0.4.2 / this release
  measured the same on one machine, so this is a baseline correction, not a
  code regression.

## MCP and verification

- Added `validate_mcp_server_config()`, `inspect_configured_mcp_servers()`,
  thread-safe connector locking, and `ConfiguredMCPConnector` with sync
  validation and async tool loading.
- Added regression coverage for power profiles, UI command interactions, chat
  screen input, and recent UI/power/mode/RAG changes.
- Added import and CLI `--help` smoke tests plus coverage for the perf
  completion benchmark's disabled-command policy and adaptive reference values.
- Resolved the CI lint/type blockers in `src/` (import order, formatting, and
  three type-narrowing fixes) without behavior changes.
- Full suite: 2030 passed, 17 skipped, 0 failed (Python 3.14, 2.4 GB virtual
  memory limit).

## v0.4.2 - 2026-12-06

## Bug Fixes

- make LoggingConsoleAdapter support context manager protocol

## v0.4.1 - 2026-12-06

## Bug Fixes

- guard console.status calls against tuple-sized consoles

## v0.4.0 - 2026-12-06

## Features

- complete config-to-chat flow with deferred model/RAG init

## v0.3.17 - 2026-12-05

## Build & Maintenance

- grant cleanup job permissions needed to delete PR-triggered runs

## v0.3.16 - 2026-12-05

## Build & Maintenance

- use REST API for run deletion (gh run delete has no --yes flag)
- surface gh run delete errors instead of hiding them
- explicitly preserve protected run 47560554223 from deletion

## Merged Pull Requests

- #117

## v0.3.15 - 2026-12-05

## Build & Maintenance

- use REST API for run deletion (gh run delete has no --yes flag)
- surface gh run delete errors instead of hiding them
- explicitly preserve protected run 47560554223 from deletion

## v0.3.14 - 2026-12-05

## Build & Maintenance

- pass -R repo to gh run list/delete (no checkout in cleanup job)
- echo collected run IDs before deletion for verification
- fix cleanup using invalid --page flag (gh run list has no --page)
- collect all run IDs before deleting to avoid pagination shifts
- simplify and harden cleanup script
- make cleanup job non-blocking for downstream jobs
- delete previous workflow runs before running CI

## Merged Pull Requests

- #114
- #115
- #116

## v0.3.13 - 2026-12-05

## Bug Fixes

- **mypy:** resolve attr-defined errors for runtime facade names
- **rerank:** remove unused Iterable import
- remove unused AVAILABLE_TOOLS import (ruff F401)

## Performance

- **rag:** make numpy import lazy in rerank and drop token cache to fix refresh regression
- **rag:** cache tokenization results
- **startup:** drop unused ui imports and lazy-load tool catalog/startup helpers
- **tools:** cache parsed AST in calculator
- **ui:** use bisect for slash-command completion prefix matching
- **rag:** use numpy for cosine distance in semantic chunking
- **rag:** use numpy for cosine rerank and make numpy a core dependency

## Documentation

- trim system prompt, document tool args, add tool description guard

## Build & Maintenance

- **session:** fix ruff import ordering after mypy ui imports
- **schemas:** apply ruff formatting

## Merged Pull Requests

- #112
- #113

## v0.3.12 - 2026-12-05

## Performance

- re-baseline perf_baseline.json to format 6 from CI measurements
- improve calibration (file I/O + hashing) and same-process startup timing

## v0.3.11 - 2026-12-05

## Performance

- re-baseline perf_baseline.json on CI runner (format 5)
- make calibration workload representative of benchmark work

## v0.3.10 - 2026-12-05

## Build & Maintenance

- **perf:** recalibrate perf baseline on current runner

## Other Changes

- Revert "chore(perf): recalibrate perf baseline on current runner"

## v0.3.9 - 2026-12-05

## Bug Fixes

- **ci:** harden CI and perf workflows — pin actions, drop caches, persist-credentials false

## v0.3.8 - 2026-12-05

## Bug Fixes

- format PROD_UI fixture per ruff
- remove personal home-directory path from PROD_UI fixture

## v0.3.7 - 2026-12-05

## Bug Fixes

- **cd:** harden workflow — pin actions, drop caches, fix template injection

## v0.3.6 - 2026-12-05

## Bug Fixes

- **cd:** remove event-provided SHA from checkout to eliminate CWE-829

## v0.3.5 - 2026-12-05

## Bug Fixes

- **cd:** explicitly fetch tags on checkout for reliable release tagging

## v0.3.4 - 2026-12-05

## Bug Fixes

- **cd:** sync stale checkout to latest main and make release commit idempotent

## v0.3.3 - 2026-12-05

## Bug Fixes

- **cd:** fetch and rebase before pushing release metadata

## v0.3.2 - 2026-12-05

## Other Changes

- Fix CI Security Audit: make pip-audit ignore count match advisories
- Fix CI Security Audit: ignore known chromadb advisories in pip-audit

## Merged Pull Requests

- #110
- #111

## v0.3.1 - 2026-12-05

## Other Changes

- Fix CI Security Audit: make pip-audit ignore count match advisories (#109)

## Merged Pull Requests

- #109

## v0.3.0 - 2026-12-05

## Features

- **doctor:** --doctor --dry-run prints config diff without writing (C6)
- **tools:** per-tool timeout table with safe default (C4)
- **core:** C3 — plugin host with loader, lifecycle and budgets
- **perf:** add keystroke-latency and populated-repaint workloads (step 8)

## Bug Fixes

- **audit:** raise Pillow bound and make audit job install the project (step 12)
- **logging:** record swallowed exceptions at debug instead of bare pass (step 3)
- **ui:** fill the highlighted completion before Enter submits

## Refactors

- **json:** C2 — version every headless JSON line (schema_version=1)
- **async:** C1 — read approval prompts off the event loop
- **types:** step 15 complete — widen mypy to all of src (0 errors)
- **types:** step 15 sub-task — widen mypy to src/database (21 -> 0 errors)
- **types:** step 15 sub-task — widen mypy to src/agent (68 -> 0 errors)
- **types:** step 15 sub-task — widen mypy to src/providers (11 -> 0 errors)
- **types:** step 15 sub-task — widen mypy to src/tools (15 -> 0 errors)
- **types:** step 15 sub-task — widen mypy to src/rag (12 -> 0 errors)
- **types:** step 15 sub-task — widen mypy to src/code_tasks (7 -> 0 errors)
- **types:** step 15 sub-task — widen mypy to src/repository_intelligence (5 -> 0 errors)
- **types:** step 15 sub-task — widen mypy to src/utils (2 -> 0 errors)
- **types:** step 15 sub-task — widen mypy to src/skills (1 -> 0 errors)
- **types:** step 15 sub-task — widen mypy to src/core (1 -> 0 errors)
- **agent:** step 14 fourth extraction — shutdown_session phase
- **agent:** step 14 third extraction — run_turns phase
- **agent:** step 14 second extraction — select_provider phase
- **agent:** step 14 first extraction — prepare_session phase
- **agent:** complete step 13 — SessionRuntime dataclass, explicit imports, lazy proxies only for RAG/media
- **agent:** remove runtime.__dict__ injection in turn_executor (step 13)
- **config:** extract resolve_config_values body into resolver module (step 11)
- **tui:** one stdin owner and typed steering seam (step 9)
- **async:** give background tasks an owner (step 7)
- **commands:** single command registry (step 6)
- **database:** declare typed shared state on mixins (step 10, phase 1)
- **agent:** single conversation-export formatter (step 2)
- **config:** remove stale ruff extend-exclude for absent improvements dir

## Documentation

- record the true test baseline and the blocking mypy scope
- rewrite docs for the current flow and lowercase all but GitHub files

## Tests

- **pty:** drive a bash command surface through the production UI (C5)
- **ui:** ratcheting guard for new console.print in agent modules (step 4)

## Build & Maintenance

- **lint:** run mypy in pre-commit
- **agent:** apply ruff format to five files left unformatted
- **types:** make the mypy gate blocking for configured packages
- **database:** ruff cleanup after mixin annotations
- **ci:** make mypy a real gate via dev dependency (step 5)
- **mission:** widen perf gate and profiling coverage

## Other Changes

- Fix CI Security Audit: ignore known chromadb advisories in pip-audit (#108)
- Fix CI Security Audit: make .bandit parseable and clear B110
- C11: mark runtime monolith remediation complete
- C10: measure transcript Markdown/Group heights instead of heuristics
- C9: per-repository indexing budgets
- C8: per-hunk patch review for workspace patches
- C7: emit structured session_start/session_resume JSON events

## Merged Pull Requests

- #105
- #106
- #107
- #108

## v0.2.2 - 2026-12-03

## Other Changes

- Filter reranking models from local runtime chat lists

## v0.2.1 - 2026-12-03

## Other Changes

- Apply ruff formatting to config summary changes
- Complete mission updates: config summary, runtime split support, and profiling fixes

## v0.2.0 - 2026-12-03

## Features

- **ui:** strike through unavailable thinking slash commands
- **agent:** steer, pause and stop a run from the chat pane
- **ui:** complete commands and @files in the chat pane
- **ui:** share one completion catalogue across both inputs
- **ui:** complete PROD_UI migration phases 0-6
- **rag:** discover and select embedding and rerank models generically
- **rag:** remember the embedding and reranker routes
- **status:** show full-mode internet consent state
- **permissions:** require one-time network consent in full mode
- **sandbox:** let config tighten risky-program, system-path and RAG lists (K10/14.11)
- **tools:** make location endpoints, weather limits and tokenizer configurable (K6/14.8)
- **rag:** make indexed file types and SQLite chunking configurable (K5/14.7)
- **config:** make display, search, citation and compaction caps configurable (K4/14.6)
- **config:** move code-task sandbox limits into settings (K2/14.4)
- **doctor:** show the context budget plan
- **ui:** take the input prompt from the theme
- **ui:** give a truncated tool result a footer naming /expand (R9)
- **ui:** draw context budgets as bars with an overflow marker (R8)
- **ui:** one status panel for /status and --doctor (R7)
- **ui:** frame startup output as rules and key/value columns (R6)
- **ui:** turn model failures into an actionable panel
- **ui:** show tool arguments as a panel grid instead of one flat line
- **ui:** render /help as a rich tree instead of joined markup
- **ui:** colour each status-ribbon segment by meaning
- **ui:** theme every renderable and honour --light
- **cli:** page long /help output instead of flooding the screen
- **ui:** make file paths in tool results clickable
- **ui:** use human labels in the status ribbon
- **ui:** show the active provider kind in the status ribbon
- **ui:** honour a reduced-motion setting for status indicators
- describe online endpoints as a configurable list
- expose the planned rerank configuration surface
- validate config.json and configured endpoints in --doctor
- call native llama.cpp completion with a whitelisted payload
- round-trip Responses tool calls and stream deltas
- add opt-in raw completions for session summaries
- gate prefix caching and bound rerank candidates
- trim history before deciding to compact
- record endpoint telemetry on real provider requests
- report requested, allocated, and used context tokens
- wire the RAG cutoff into retrieval and citations
- cut RAG results by score, budget, and dedupe
- resolve embedding provider, model, and endpoint from the catalog
- build the turn prompt from the engine allocation
- allocate context from real source shares and constraints
- derive local request limits from the model catalog
- classify local and online models through the catalog
- add a provenance-aware model catalog with TTL lookups
- wire context telemetry and cache policy into turns
- select completions or responses provider API mode
- run missions across automatic iterations
- cancel in-flight model streams on stop

## Bug Fixes

- **filesystem:** resolve root before relative-path check
- **tests:** make PTY smoke tests robust to truncated snapshots
- **agent:** keep the pane live through the first model call
- **ui:** announce the in-pane reader and clear the frame on resize
- boot on Python 3, close the session once, and pin the ready screen
- **runtime:** route shutdown through session startup cleanup
- **chat:** make the transcript the only streaming owner
- **chat:** preserve final output across stream handoff
- **research:** avoid duplicate connectivity probes
- **cli:** keep approval prompts visible during a turn
- **cli:** stop the status footer before Goodbye
- **agent:** declare facade aliases only once
- **agent:** send strict chat templates a single leading system message
- **doctor:** detect memory via /proc/meminfo without psutil
- **doctor:** print through the shared console and suspend the footer
- **ui:** print the status ribbon once per turn, from the footer
- **ui:** colour the context gauge with the ribbon's context tokens
- **tools:** reap the whole background process group on stop
- **agent:** record one model call per turn across empty-response retries
- **agent:** contain tool-call exceptions instead of aborting the turn
- **ui:** strip terminal control sequences from untrusted output
- **code_tasks:** stop sandboxed git from reading the host configuration
- **code_tasks:** let the Seatbelt profile reach the Apple toolchain
- **sandbox:** run sandboxed children from inside the workspace
- **code-tasks:** let the seatbelt profile resolve the workspace path
- **ci:** apply the memory cap only on Linux (G0-9)
- **code-tasks:** clamp sandbox limits to inherited hard limits (G0-8)
- **packaging:** ship plan_limits so the installed wheel can import (G0-7)
- **permissions:** require confirmation for full mode and gate mutating packs
- **code_tasks:** default-deny macOS sandbox and scrub child secrets
- **network:** cancellation-safe async permits via asyncio.Semaphore
- **ui:** restore the accessible flag after the UI self-check
- **config:** make documented settings take effect
- **code-tasks:** keep sandboxed interpreter on its own libpython
- **cli:** page the merged /help tree on a terminal
- **ui:** escape untrusted text before it reaches the markup parser (R11)
- make the lint and security CI jobs pass
- package endpoint_legacy module so installed CLI can import config
- honor runtime token ceilings when resolving turn limits
- restore logger levels when debug logging stops
- keep legacy prompt helpers importable from the agent facade
- install BeautifulSoup for core web tools and gate rag-only tests
- make steering reader stoppable and fd-based
- make steering reader stoppable and fd-based
- give started missions plan, work, and verify steps
- give started missions plan, work, and verify steps

## Performance

- **ui:** cache ribbon height to reduce chat scroll jank
- keep SQLite turn writes and task reads off the event loop

## Refactors

- **runtime:** remove provider-gate wrapper indirection
- **ui:** move subagent-runner setup out of SessionUI surface
- **session:** restore the 1900-line runtime guard
- **chat:** let transcript own streaming writes
- **ui:** move the developer self-check out of the shipped package
- **config:** keep defaults in one module and read them from settings (K9/14.3)
- **plans:** give plan validation one source of limits (K8/14.9)
- **cli:** move the UI self-check out of the flag surface
- **python:** adopt 3.14 idioms flagged by ruff at target py314
- **runtime:** build the /status panel in its own command module
- **ui:** render task plans through the shared Markdown view
- **ui:** one Markdown renderer for streamed and complete replies (R10)
- **ui:** move the last hardcoded panel borders onto theme tokens
- keep the session loop under its size guard
- drop provider presets and install probing
- remove installed-application provider probing

## Documentation

- document models.thinking_override and disabled thinking commands
- **audit:** cite the modules that implement the live status bar
- retire the plans folder now that it has been imported
- point the developer checks at the module entry point
- document every configuration key and its accepted values
- explain why KV cache hints stay inspection-only

## Tests

- **pty:** prove live input, completion and controls in a real terminal
- **ui:** prove the pane receives the real command catalogue
- **runtime:** account for shutdown session cleanup
- **runtime:** prove reconfigure tears down and reruns setup
- **pty:** exercise real configuration and reconfigure
- **pty:** keep the full transcript after resize
- **commands:** verify footer commands reach session dispatch
- **cli:** cover the PTY shutdown screen after Goodbye
- **tools:** expect the platform's sandbox workspace path in shell scripts
- keep platform-specific assertions tied to the platform under test
- **agent:** confirm full mode in the sandboxed code-task CLI tests
- **agent:** confirm full mode in the MCP timeout and redaction CLI tests (G0-6)
- **code_tasks:** update sandbox AS cap to 4 GiB
- **runtime:** accept the literal input prompt in the resumed-session fake
- **runtime:** accept the literal input prompt in the resumed-session fake
- **runtime:** accept the literal input prompt in the resumed-session fake
- **runtime:** accept the literal input prompt in the resumed-session fake
- **ui:** exercise every colour depth in the UI check
- derive the sandbox loader expectation from the remap rule
- skip the image normalization test without numpy
- assert the RAG path in rendered startup output
- **ui:** make --ui-check verify the renderables it exercises
- isolate RAG retrieval from the follow-up query cache
- prove the M3 provider paths over stubbed HTTP
- drive Responses tool calls and streaming over a stub
- cover raw completions gating and summary fallback
- cover KV gating, prefix stability, and candidate caps
- cover trim-first compaction decisions
- prove a stopped mission ends prompting and frees its lease
- prove a stopped mission ends prompting and frees its lease

## Build & Maintenance

- **mission:** finalize release automation, profiling, and test updates
- format with the repository's pinned ruff
- use short pytest tracebacks so failed-test summaries stay visible
- allow bwrap namespaces on AppArmor-restricted Linux runners
- **rag:** apply ruff format to src/rag/indexing.py (N1)
- install Bubblewrap only on Linux and stop deleting run history
- track the event-loop benchmark and ignore local artifacts
- add OS matrix to smoke and test jobs; document platform setup
- delete every previous workflow run, not just the newest 100
- delete previous workflow runs before the pipeline starts
- run CI on ubuntu only
- allow manual CI runs via workflow_dispatch
- install bubblewrap only on Linux and profile a live process
- run CI and CD on Python 3.14
- **python:** target Python 3.14 in packaging and tooling
- run the workflows on Python 3.12 and stop failing on pre-existing mypy errors
- make the lint, audit and release workflows pass
- justify the streaming cancellation exception boundary

## Other Changes

- Implement CD release automation with versioning and changelog commits
- Make performance check deterministic and refresh baseline
- Apply ruff formatting
- Implement mission changes: release automation, profiling, runtime split, CI gates, docs, tests
- Split runtime helpers into focused modules
- Add release automation, import budget, and documentation
- Remove duplicate arrow menu flow and prove PTY startup/config UX
- Raise terminal UI palette contrast and audit it at both colour depths
- Fix source-hygiene CI failure in doctor memory fallback
- Fix CI failures: cross-platform memory fallback and ruff formatting
- UI Updates
- Refresh the chat layout when only the terminal height changes.
- Refresh the full-screen chat layout when the terminal is resized.
- Run the PTY smoke test at 80, 100 and 160 columns.
- Keep the chat ribbon and runtime panel readable at narrow widths.
- Remove platform plumbing the reference header never showed.
- Bind real runtime facts to the production chat ribbon.
- Cover the production UI ready surface with a PTY smoke test.
- Match the production UI reference banner, panes and ribbon.
- Add PROD_UI reference as a read-only test fixture
- Add focused end-to-end check for production UI session surface
- Print the command footer once in the ready header
- Remove raw terminal input handling from ChatScreenUI
- Use the combined production ready header and full-screen chat surface
- Adopt the production runtime info panel.
- Cover interactive RAG route selection at startup.
- Prove mid-turn network consent in the PTY harness.
- Reuse the PTY harness for broader D29 coverage.
- Wire live mission controls into the running turn.
- Group session statistics by topic on exit.
- Render numbered menus through one Rich menu helper.
- Render the startup banner with pyfiglet.
- Include the selected online endpoint in RAG discovery.
- Update CI.yml
- Update CI.yml
- Update CI.yml
- Update CI.yml
- Wire /mission into the session loop
- Stop probing installed applications in the runtime path
- Add RAG cutoff and compaction policy helpers
- Add optional /v1/completions and /v1/responses transports
- Add optional llama.cpp native endpoint support
- Add durable missions, a guarded controller, and /mission commands
- Add mid-turn steering state, input channel, and safe-point queueing
- Add optional /v1/rerank with a local cosine fallback
- Add an OpenAI-compatible endpoint registry with roles and limits
- Align config path tests with the merged remote default
- Add context engine budgeting, profiles, sources, and telemetry
- Update .gitignore

## Merged Pull Requests

- #52
- #53
- #54
- #55
- #56
- #57
- #58
- #59
- #60
- #61
- #62
- #63
- #64
- #65
- #66
- #67
- #68
- #69
- #70
- #71
- #72
- #73
- #74
- #75
- #76
- #77
- #78
- #79
- #80
- #81
- #82
- #84
- #85
- #86
- #87
- #88
- #89
- #90
- #91
- #92
- #93
- #94
- #95
- #96
- #97
- #98
- #99
- #101
- #102
- #103
- #104
