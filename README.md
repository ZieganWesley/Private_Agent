# Private Agent

Local-first, privacy-focused terminal AI agent: it runs chat models through
Ollama, LM Studio or llama.cpp (or an OpenAI-compatible endpoint you approve),
keeps memory and task plans in SQLite, and grounds answers in a local RAG index.
Tools are permission-gated and sandboxed; nothing leaves the machine unless an
online provider or a research request is approved.

[![CodeQL](https://github.com/ZieganWesley/Private_Agent/actions/workflows/github-code-scanning/codeql/badge.svg?branch=main)](https://github.com/ZieganWesley/Private_Agent/actions/workflows/github-code-scanning/codeql)
[![CI](https://github.com/ZieganWesley/Private_Agent/actions/workflows/CI.yml/badge.svg?branch=main)](https://github.com/ZieganWesley/Private_Agent/actions/workflows/CI.yml)
[![CD](https://github.com/ZieganWesley/Private_Agent/actions/workflows/CD.yml/badge.svg?branch=main)](https://github.com/ZieganWesley/Private_Agent/actions/workflows/CD.yml)

## How a session flows

1. `private-agent` parses flags (`src/cli.py`) and loads the merged
   configuration (`~/.config/private_agent/private_config.conf` plus the
   project's `.private_agent/settings.json`). The user file is section-based
   INI; legacy `private_config.json` files are migrated on first load.
2. The runtime starts the session, selects a provider and model
   (`agent/provider_selection.py`), and binds it once.
3. The chat surface (`agent/session/session_orchestration.py` →
   `ui/session_ui.py`) draws the full-screen layout: ready header,
   conversation pane, input pane and live status ribbon.
4. Each turn (`agent/turn_executor.py`) builds bounded context, streams the
   model reply, runs authorized tools through the sandbox, and prints one
   `[Turn]` summary.
5. Slash commands are handled by `agent/command_dispatch.py`; memory, tasks,
   missions, skills and RAG state persist in local SQLite.
6. On exit the runtime closes clients, tasks and temporary state and saves a
   session summary.

Details: [architecture](docs/architecture.md) · [UI ownership](docs/ui-architecture.md).

## Features

- **Local-first models** — Ollama, LM Studio and llama.cpp discovery with role
  routing: embedding and reranker models are filtered out of the chat list and
  stay available for retrieval.
- **Full-screen chat surface** — one live layout with a conversation pane,
  input pane and status ribbon; `/` opens a scrollable completion list
  (`↑`/`↓` move the highlight in drawn order, `Enter` fills the highlighted
  command, `Tab` completes or cycles, disabled entries stay struck through and
  `Tab` skips them).
- **Local RAG** — chunking, indexing, retrieval, reranking with a circuit
  breaker, route selection, and per-turn citations.
- **Persistent memory** — SQLite conversations, episodic and learned memory,
  session summaries, resume (`--resume`), session listing.
- **Missions and plans** — `/mission` runs an agentic loop to a verified goal
  with typed step evidence; `/plan`, `/tasks`, `/steer`, `/pause`, `/resume`
  and `/stop` control it.
- **Permission-gated tools** — filesystem, shell, network/web, media, memory,
  planning and RAG tools; every mutating action is approved and sandboxed
  (`bubblewrap` on Linux, sandbox profiles on macOS), with bounded tool rounds
  and calls.
- **Skills and custom commands** — markdown skills, project/user slash
  commands from `.private_agent/commands`.
- **Context engine** — profile-aware context assembly, compaction at a
  threshold, hard caps on history and stored tool output.
- **Online providers, gated** — explicit per-session consent, retries, and
  `THINKING_OVERRIDE` for thinking commands a provider does not advertise.
- **Accessible UI** — `PRIVATE_AGENT_ACCESSIBLE=1`, `NO_COLOR`, WCAG AA
  palette contrast, and struck-through disabled commands.
- **Operations** — `--doctor` diagnostics, `--list-sessions`, redacted JSONL
  debug logging, MCP servers, hooks and code-task isolation.

Full feature list: [docs/features.md](docs/features.md).

## Use cases

- **Ask your own machine** — chat, summarize and question local documents
  through RAG without sending them to a hosted API.
- **Repository work** — explore a workspace, plan a change, run its tests in
  an isolated coding workspace, and inspect the diff before applying it.
- **Guarded automation** — let the agent run shell and file tools under a
  permission mode you choose (`manual`, `auto`, `full`) inside a sandbox.
- **Long, resumable sessions** — keep context compacted across hours of work
  and resume a saved session later with `--resume`.
- **Verified missions** — hand over a goal and let the mission loop iterate
  until its checks pass, steering or pausing it mid-run.
- **Model and hardware evaluation** — compare local runtimes and models, check
  hardware placement, and benchmark retrieval quality on your own corpus.
- **Offline-first workstations** — run with no network at all, then approve
  one online request when you want one.

## Quick start

```bash
pip install "git+https://github.com/ZieganWesley/Private_Agent.git@main"
private-agent             # start a session
private-agent --doctor    # validate config, paths and environment
```

Python 3.14 is required; Linux, macOS and WSL2 are supported (native Windows
is refused with a WSL pointer). Inside the session type `/` for commands, `/help`
for help, or `exit` to leave.

Install options, extras (`.[ollama]`, `.[rag]`, `.[media]`, `.[all]`), WSL,
macOS and Termux setup: [docs/installation.md](docs/installation.md).

## Benchmarks

All numbers below were measured on GitHub Actions `ubuntu-latest`
(Ubuntu 26.04, Python 3.14.10) on 2026-12-06; the performance gate compares
ratios against a calibration workload, so they are largely hardware
independent. A second run showed ~15% runner variance, so the baseline uses
that slower run and leaves 20% headroom while still failing real regressions.

| Benchmark | Current CI ratio | Gate baseline | Command |
|---|---:|---:|---|
| Startup import (`import agent.runtime` in a child) | 1.5559 | 1.5559 | `scripts/perf_check.py --check` |
| RAG chunking and indexing (300-file corpus, `rag_refresh`; file reads excluded) | 0.0197 | 0.0197 | `scripts/perf_check.py --check` |
| Scroll render (populated screen) | 0.0055 | 0.0055 | `scripts/perf_check.py --check` |
| Slash completion (large catalogue) | 0.0000 | 0.0030 | `scripts/perf_check.py --check` |
| Calculator/tool evaluation | 0.0005 | 0.0005 | `scripts/perf_check.py --check` |
| Sandbox path validation | 0.0001 | 0.0001 | `scripts/perf_check.py --check` |
| Keystroke latency (live input repaint) | 0.0034 | 0.0034 | `scripts/perf_check.py --check` |
| Populated repaint | 0.0034 | 0.0034 | `scripts/perf_check.py --check` |
| Adaptive power profile (1000 calls) | 1.736 ms | reference only | `scripts/perf_check.py --check` |
| Responsive ribbon (150 renders) | 113.457 ms | reference only | `scripts/perf_check.py --check` |

| Measurement | Result | Gate |
|---|---:|---|
| Core import time (`cli`, `agent.runtime`, `config`) | 0.870 s | 1.50 s Linux / 2.50 s macOS budget, `scripts/check_import_budget.py` |
| Startup import (wall clock, reference) | 0.994 s | informational |
| Full test suite | 2059 passed, 17 skipped | `pytest -q` (~239 s) |
| Deep profiling workloads | 13 compared | `scripts/regenerate_deep_profiling_baseline.py --check` |
| Repository index (185 files, 2600 symbols) | 1.145 s (was 1.847 s) | `scripts/benchmark_rag.py` |

Reproduce the gates:

```bash
python scripts/perf_check.py --check
python scripts/check_import_budget.py
python scripts/regenerate_deep_profiling_baseline.py --check
pytest -q
python scripts/benchmark_rag.py --documents <folder> --queries <queries.json> --top-k 5 --repeats 3
```

Measurement rules, recorded hotspots and deep profiling coverage:
[docs/performance.md](docs/performance.md).

## Built-in tools

Every tool is permission-gated and (where applicable) sandboxed. Each tool
exposes a non-empty description; `tests/unit/test_tools.py::test_every_registered_tool_exposes_non_empty_description`
guards that in CI. Tool arguments are self-documenting via Pydantic schemas in
`src/tools/schemas.py`.

Categories:

- **Filesystem / workspace**: `read_local_file`, `edit_local_file`,
  `list_directory`, `search_workspace_files`, `search_workspace_text`,
  `search_workspace_symbols`, `preview_workspace_patch`,
  `preview_workspace_patch_hunks`, `apply_workspace_patch`,
  `rename_workspace_file`, `delete_workspace_file`
- **Git**: `inspect_workspace_git`, `create_git_branch`, `stage_git_changes`,
  `commit_git_changes`, `create_pull_request`
- **Shell / processes**: `run_shell_command`, `start_background_process`,
  `get_background_process_status`, `stop_background_process`,
  `list_background_processes`
- **Web / network**: `web_search`, `fetch_webpage`, `download_web_file`,
  `fetch_current_location`, `get_weather`
- **Media**: `capture_webcam_image`, `load_workspace_image`,
  `load_workspace_video`, `list_microphone_devices`, `record_microphone_audio`,
  `transcribe_workspace_audio`, plus `download_media*`/`fetch_media`/`search_media`
  aliases
- **Memory / history**: `read_chat_history_from_sqlite`,
  `search_chat_history_in_sqlite`, `delete_chat_history_from_sqlite`,
  `delete_chat_history_entry_from_sqlite`
- **Planning / tasks**: `create_task_plan`, `inspect_task_plan`, `update_todo_step`,
  `revise_task_plan`, `read_table_schema`, `ask_user`
- **RAG / repository intelligence**: `search_documents`, `index_repository`,
  `find_symbol`, `find_definition`, `find_references`, `find_callers`,
  `find_callees`, `find_dependencies`, `trace_execution_flow`,
  `build_repository_graph`, `trace_impact`, `trace_architectural_path`,
  `get_repository_graph`, `get_repository_map`, `record_architecture_decision`,
  `recall_architecture`, `get_agent_metrics`
- **Skills / capabilities**: `create_skill`, `enable_capability`
- **Documents**: `create_docx`, `create_xlsx`, `create_pdf`
- **Utilities**: `calculate`, `get_local_datetime`, `run_subagent`

## Documentation

- [Installation](docs/installation.md) — install paths, extras, WSL, macOS, Termux.
- [Features](docs/features.md) — every capability, disabled-command UX and `THINKING_OVERRIDE`.
- [Configuration](docs/configuration.md) — the section-based `.conf` format, every key and default, project overrides and validation rules.
- [Architecture](docs/architecture.md) — runtime flow and module map.
- [UI and accessibility](docs/ui.md) — full-screen surface, accessible mode, palette.
- [UI architecture](docs/ui-architecture.md) — surface ownership, footer modes, guard tests.
- [Testing](docs/testing.md) — suites, CI gates, PTY smoke coverage, baselines.
- [Performance](docs/performance.md) — design rules, benchmarks, import budget, profiling.
- [Releasing](docs/releasing.md) — release automation, checklist, hotfix and recovery.
- [Audit](docs/audit.md) — security, performance and UI findings, debug logging.
- [Optimization guide](docs/dev_guidelines/optimization_guide.md) — measured optimization techniques.
- [Media download tool](docs/tools/media-download.md) — tool aliases, parameters, behavior.
- [Agent guidance](AGENTS.md) — source layout and implementation rules for contributors.

## CI and releases

CI runs lint, blocking MyPy over every module in `[tool.mypy] files` (all of `src`), the import budget,
the smoke suite with import-time assertions, the full test suite, security scans
(`bandit`, `pip-audit`) and the performance gate. CD derives the next version
from Conventional Commits, writes `CHANGELOG.md` and release notes, builds and
verifies the distributions, publishes the `vX.Y.Z` GitHub Release with notes,
an asset manifest and `SHA256SUMS.txt`, then commits the version metadata back
to `main`. See [docs/releasing.md](docs/releasing.md).

## License and security

[LICENSE](LICENSE) · [SECURITY.md](SECURITY.md) — report vulnerabilities
through GitHub Security Advisories, never in a public issue with exploit details.
