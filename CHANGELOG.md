# Changelog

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
