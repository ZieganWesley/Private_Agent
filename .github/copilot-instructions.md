# Copilot Instructions

## Project shape

Private Agent is a local-first Python CLI built around local model runtimes,
SQLite, and a workspace-scoped tool system. The entry point is `src/cli.py`
(`private-agent`); `python -m private_agent` is not a supported entry point.

The code lives directly under `src/` (`src/agent`, `src/ui`, `src/tools`,
`src/rag`, `src/config`, `src/database`, `src/sandbox`, `src/code_tasks`,
`src/utils`), not under a nested `private_agent/` package.

`src/agent/runtime.py` orchestrates the session: startup, provider/model
binding, conversation turns, planning and coding workflows, tool execution, and
shutdown. The runtime was split into focused modules that keep their own work:

- `src/agent/provider_selection.py` — provider and model selection flows.
- `src/agent/turn_executor.py` — agent CLI session and turn execution,
  including starting the chat surface.
- `src/agent/command_dispatch.py` — slash/command handlers; `interactive.py`
  re-exports them for compatibility.
- `src/agent/session/` — session orchestration, resume, state, stats, summary.

`agent/__init__.py` is a compatibility facade over the runtime and helper
modules; new code should import from the owning module.

Supporting subsystems:

- `src/config/` loads and validates per-user JSON configuration; settings are
  grouped by concern and exposed from `src/config/__init__.py`.
- `src/database/` owns SQLite conversation history, episodic and learned
  memory, and persistent tasks, plans, skills, missions and provider records.
- `src/rag/` chunks local files, indexes them in Chroma, and combines vector
  similarity with BM25 retrieval. The runtime adds retrieved documents and
  citations to model context.
- `src/tools/` contains the built-in LangChain tools and their network, media,
  memory, planning, filesystem, and shell helpers; MCP tools are registered
  alongside them.
- `src/sandbox/` enforces workspace path boundaries and isolated command
  execution; Linux sandboxing requires the fail-closed prerequisites documented
  in `docs/INSTALLATION.md`.

Keep permission decisions and side effects distinct: session tool permissions,
coding workspace access, external-network consent, and per-use local media
approval are separate policies. Preserve bounded execution and explicit failure
reporting when extending tools or runtime workflows.

## Roadmap-driven development

Use `docs/improvements.md` and `docs/AUDIT.md` for known review findings and
follow-up direction; there is no `known_issues.md`. Treat roadmap items as future
direction unless the current code proves they are implemented. Do not implement a
whole roadmap phase in one change unless explicitly asked.

Apply privacy-first and resource-efficiency goals without sacrificing
correctness. Prefer bounded memory and context, incremental or cached work where
data changes are detectable, controlled concurrency, and deterministic cleanup of
clients, tasks, and temporary state. For performance-sensitive changes, use
representative benchmarks or existing measurements to establish a baseline and
verify the effect; avoid claiming improvements without evidence.

## Performance coding practices

Treat `docs/dev_guidelines/optimization_guide.md` as a source of hypotheses,
not as measured results for this application.

- Find the measured bottleneck and record a repeatable baseline with
  representative input sizes. Compare the same workload before and after,
  including latency and peak-memory evidence where relevant.
- Use `scripts/benchmark_rag.py` for retrieval changes (index-build time, query
  latency, recall@k, mean reciprocal rank); see the README for required
  arguments and Ollama setup.
- Prefer algorithmic improvements when the access pattern supports them. A set can
  improve repeated membership checks, but account for construction and memory
  cost and preserve ordering or duplicate semantics where callers rely on them.
- Remove copies or materialization only when object ownership and lifetime are
  clear. Do not mutate caller-owned or shared state merely to save an
  allocation. Use lazy/bounded iteration only when the consumer does not need the
  complete result.
- Add caches only with an explicit bound, lifetime, and invalidation strategy.
  Keep context, task, request, and concurrency limits intact.
- Apply `__slots__`, preallocation, local-function rewrites, `bisect`, or
  operator substitutions only when profiling the actual workload demonstrates a
  benefit and compatibility/semantic constraints are covered by tests.
- Review `ruff check src tests --select PERF` findings individually. A
  `try`/`except` or snapshot copy inside a loop may be intentional for
  per-item error isolation or safe mutation during iteration; do not remove those
  guarantees to silence a lint finding. Keep expected failures observable
  through the existing logging and user-facing error paths.

## Build, test, and lint

Install the package and development tools with:

```sh
python -m pip install -e ".[dev]"
```

The project requires Python 3.14.

The tests use pytest and mock model/services, so they do not require Ollama,
network access, or a GPU:

```sh
pytest -q
pytest tests/unit -q
pytest tests/integration -q
pytest tests/unit/test_database.py -q
pytest tests/unit/test_database.py::test_persistent_memory -q
pytest -k "permission and full" -q
```

Run the static checks:

```sh
ruff check .
ruff format --check .
mypy --ignore-missing-imports src
mypy --ignore-missing-imports src/ui src/config
```

CI additionally runs the import budget, the performance benchmark gate, PTY smoke
tests, and security scans. Runtime dependencies are declared only in
`pyproject.toml`.

## Repository conventions

- Add runtime dependencies to `[project].dependencies` in `pyproject.toml`;
  development and optional media/RAG dependencies belong in their existing
  optional-dependency groups.
- Add configuration defaults to the matching section of `DEFAULT_CONFIG` in
  `src/config/defaults.py`; preserve the categorized configuration and legacy
  key migration behavior, and document new keys in `docs/CONFIGURATION.md`.
- Tool implementations belong with their domain helpers under `src/tools`.
  Keep tool authorization, network consent, workspace validation, and
  per-operation approval behavior aligned with the existing policies and
  schemas.
- Keep persistent state in the existing SQLite/memory and RAG layers rather than
  adding parallel stores. RAG indexing/retrieval should retain source metadata
  and citations.
- Tests live under `tests/unit/` and `tests/integration/`. They commonly use
  pytest fixtures, `monkeypatch`, temporary paths/databases, and mocked
  external clients; async cases use `pytest.mark.asyncio`. Reuse the
  `temp_db` and `temp_workspace` fixtures from `tests/conftest.py` where
  applicable.
- Releases follow Conventional Commits and are automated by CD; see
  `docs/RELEASING.md`.
