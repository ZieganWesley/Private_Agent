# AGENTS.md — Private Agent

## Project Context
Private Agent is a local-first, privacy-focused terminal AI agent. It runs chat
models through local runtimes (Ollama, LM Studio, llama.cpp) or approved
OpenAI-compatible online endpoints, keeps memory and task plans in SQLite,
supports local RAG, skills, and permission-gated tools. Nothing leaves the
machine unless an online provider or research request is approved.

## Source Layout
- `src/cli.py` — entry point and CLI flags.
- `src/agent/runtime.py` — session loop and orchestration: startup, provider
  binding, turn execution, tool authorization/dispatch, shutdown.
- `src/agent/provider_selection.py` — provider and model selection flows.
- `src/agent/turn_executor.py` — agent CLI session and turn execution.
- `src/agent/command_dispatch.py` — slash/command handlers (export,
  maintenance and friends); `agent/interactive.py` re-exports them.
- `src/agent/session/` — session orchestration, startup/resume, state, stats,
  summaries, turn loop and turn limits.
- `src/agent/context/` — context engine, manager, policy, profiles, cache and
  telemetry.
- `src/agent/providers/` — provider clients, fallback, reporting and resume.
- `src/agent/commands/` — command implementations (`help`, `status`, `plan`,
  `skills`, `tasks`, `mission`, `think`, maintenance).
- `src/agent/*.py` — permissions, prompts, compaction, memory context,
  thinking availability, missions, task orchestration, agent metrics,
  subagents, undo, streaming.
- `src/ui/` — Rich terminal UI: console, theme, status bar, spinner,
  transcript, full-screen chat surface (`ui/chat_screen.py`), completion
  (`ui/completion.py`), session facade (`ui/session_ui.py`).
- `src/tools/` — filesystem, network, web/media, memory, planning, RAG tools.
- `src/rag/` — chunking, indexing, retrieval, reranking, route selection
  (heavy imports stay lazy).
- `src/utils/` — run logging (`src/utils/run_logging.py`) and shared helpers.
- `src/database/` — SQLite memory: conversations, episodes, learning, tasks,
  skills, missions, provider records.
- `src/sandbox/` — Linux/macOS command isolation.
- `src/code_tasks/` — isolated coding workspaces and tests.
- `src/config/` — section-based `.conf` loading and migration, defaults, typed settings and the validated config summary.

`agent/__init__.py` is a compatibility facade that falls back to the helper
module that now owns each exported name.

## Implementing Features
1. Keep heavy imports lazy; import inside functions or behind `__getattr__`.
2. Respect permission modes and workspace boundaries; never bypass sandbox.
3. Add tools through `src/tools` and register in `AVAILABLE_TOOLS`.
4. Keep UI output through `src/ui` facades; do not call `console.print` directly
   in business modules.
5. Preserve exception handling; report failures concisely and continue safely.
6. Bound in-memory context: trim `chat_history`, compact when threshold is met,
   and avoid storing unbounded tool output.
7. Add tests in `tests/unit` or `tests/integration` and run `pytest -q`.

## Configuration
User settings live in `~/.config/private_agent/private_config.conf` as
`[section]` INI; project overrides stay JSON in `.private_agent/settings.json`
and `settings.local.json`. Add new defaults to `src/config/defaults.py`, read
them through `src/config/settings.py`, and document them in
[docs/configuration.md](docs/configuration.md). Legacy `private_config.json`
files are migrated on first load.

## Feature List
See [docs/features.md](docs/features.md) for features, use cases and the
disabled-command UX.

## Performance and Memory
- Lazy-load optional/heavy modules (RAG, media, skills, learning).
- Use sets for membership checks and avoid copies in hot paths.
- Keep context compaction enabled; cap history and truncate stored messages.
- Prefer bounded queues/deques and explicit cleanup for caches.
- Profile with `python -X importtime` and `cProfile` before optimizing.
- Measure against the recorded baselines rather than claiming a speedup:
  `python scripts/perf_check.py` (startup, RAG chunking and indexing, scroll
  render, completion, tool evaluation, sandbox validation, keystroke latency
  and repaint; adaptive power and responsive ribbon are recorded as references)
  and `tests/unit/test_deep_profiling.py` (RAG/tools/sandbox deterministic
  workloads). `tests/unit/test_rag_refresh_reads.py` guards the real RAG
  indexer's content-read count, since the timed `rag_refresh` gate covers
  chunking and indexing only.

## Developer Checks
Install the development extras once:

```sh
python -m pip install -e ".[dev]"
```

Run the checks CI enforces:

```sh
ruff check .
ruff format --check .
mypy
python scripts/check_import_budget.py
python scripts/perf_check.py --check
# Linux: keep the suite inside the CI memory ceiling.
ulimit -v 2400000 && pytest -q
```

Supplementary checks:

- `python scripts/validate.py` — run the CI checks and installed-CLI smoke flows
  from one local command (use `--skip-perf`, `--skip-tests`, `--skip-audit`,
  `--skip-static` or `--skip-smoke` to shorten a run).
- `bandit -r src -c .bandit` and `pip-audit` are part of the dev extras as
  well as the CI audit job.
- `python scripts/ui_check.py` — UI-only self-check (development aid, not shipped).
- `python scripts/regenerate_deep_profiling_baseline.py` — refresh the deep
  profiling metrics after an intended workload change.
- `private-agent --doctor` — environment diagnostics.
- `actionlint .github/workflows/*.yml` — validate workflow syntax.

## Releases
Releases are automated from Conventional Commits by `.github/workflows/CD.yml`
through `scripts/release_plan.py` (version, `CHANGELOG.md`, release notes) and
`scripts/generate_changelog.py`. See [docs/releasing.md](docs/releasing.md) for
the automated release, the checklist, hotfix and recovery procedures.
