# Testing

## Setup

The tests use pytest with mocked models and services, so they do not need
Ollama, a GPU, or network access.

```sh
python -m pip install -e ".[dev]"
```

The project targets Python 3.14.

## Running tests

```sh
# CI runs the suite under a 2.4 GB virtual-memory ceiling on Linux.
ulimit -v 2400000 && pytest -q
pytest tests/unit -q               # unit tests
pytest tests/integration -q         # integration tests
pytest -k "permission and full" -q  # focused selection
```

Useful focused runs:

```sh
pytest tests/unit/test_providers.py -q
pytest tests/unit/test_model_selection.py -q
pytest tests/unit/test_ui_boundaries.py -q
pytest tests/unit/test_thinking_availability.py -q
pytest tests/unit/test_chat_screen_input.py -q
pytest tests/unit/test_turn_limits.py -q
pytest tests/unit/test_agent_metrics_wiring.py -q
pytest tests/agent_eval -q
pytest tests/integration/test_prod_ui_pty_smoke.py -q
```

## Suites

- `tests/unit/` — configuration, providers, model catalog/selection, RAG routes
  and reranking, tools, UI, permissions, profiling and safety checks.
- `tests/unit/test_chat_screen_input.py` — the input pane's completion and
  steering behaviour at the stream level: `↑`/`↓` order, `Enter` autofill,
  `Tab` acceptance and cycling, disabled entries, `Escape`, `Ctrl+U`, live
  steering and `Ctrl+C`.
- `tests/integration/` — the agent runtime session loop, RAG route startup, and
  the PTY tests that drive the shipped CLI through a pseudo-terminal.
- `tests/unit/test_smoke.py` — imports the public packages and runs the CLI
  `--help`, so a broken entry point or missing module fails before the full
  suite starts.
- `tests/unit/test_config.py` — section-based `.conf` parsing, default-file
  creation, legacy JSON loading, project overrides and typed value validation.
- `tests/unit/test_deep_profiling.py` and
  `tests/unit/deep_profiling_baseline.json` — deep RAG/tools/sandbox
  profiling coverage with recorded deterministic metrics.
- `tests/unit/test_rag_refresh_reads.py` — deterministic guard that runs the
  real RAG indexer on a fixed corpus and checks that each new or changed file
  gets exactly one content read. It covers the read count that the timed
  `rag_refresh` chunking/indexing gate excludes.
- `tests/unit/test_turn_limits.py` — local caps, online consent and skill
  iteration bounds.
- `tests/unit/test_agent_metrics_wiring.py` — best-effort tool and turn
  metric recording.
- `tests/agent_eval/` — scripted mission guards, evidence checks, tool limits
  and metrics recording; run with `scripts/agent_eval.py`.

Current baseline on this machine: 2159 passed, 17 skipped, 0 failed
(unit: 2003 passed, 12 skipped in 104.87 s; integration: 156 passed,
5 skipped in 185.50 s), run with `ulimit -v 2400000`.

## PTY smoke coverage

`tests/integration/pty_cli.py` runs the real CLI in a PTY, feeds scripted
keypresses after the invisible prompt/ready markers, and renders the captured
bytes back into a screen. It covers:

- `test_prod_ui_pty_smoke.py` — ready header and input pane at 80/100/160
  columns, width and height resizes, the real configuration flow, transcript
  reflow after tool output, and disabled-command completion struck through and
  skipped by `Tab`.
- `test_prod_ui_pty_menus.py` — provider/model and directory menus.
- `test_prod_ui_pty_live_input.py` — steering input during a turn.
- `test_cli_pty_shutdown.py` — clean shutdown from the PTY.

These tests wait for `pa-app-ready`/`pa-live`, so a frame is painted before
they type into it; a failure there is a real bug, not a test race. Fix the
source until the PTY behaviour matches the documented UX instead of weakening
an assertion.

## CI gates

`.github/workflows/CI.yml` runs:

- the pre-commit hook chain (`ruff check`, `ruff format`, `mypy`) on the same
  source tree

- `ruff check .` and `ruff format --check .`
- `mypy` — blocking for every module in `[tool.mypy] files`, which covers
  all of `src`
- `python scripts/check_import_budget.py` — core import must stay within 1.5 s
  on Linux (2.5 s on macOS, whose Intel runner starts slower); it uses the
  median of five runs and also acts as the startup budget assertion
- the smoke job on Linux, ARM and macOS, which builds and installs the wheel,
  imports the public packages, runs the import-time budget, and drives the
  installed `private-agent` through `--help`, `--doctor --dry-run` and a
  headless `--debug-model` JSON run on every operating system
- `pytest -q` — full suite on the Linux runners
- PTY smoke coverage (`tests/integration/test_prod_ui_pty_smoke.py`,
  `test_prod_ui_pty_menus.py`, `test_prod_ui_pty_live_input.py`)
- `bandit -r src -ll` and `pip-audit`
- `python scripts/perf_check.py --check` — performance benchmark gate
  (startup, RAG chunking and indexing, scroll render, completion, tool
  evaluation, sandbox validation, keystroke latency and repaint). The gate uploads
  `perf-report.txt` so a failure can be diagnosed from the exact ratios, and
  allows 20% growth over the recorded baseline before failing.

`.github/workflows/perf.yml` runs the performance benchmark gate on a weekly
schedule and on demand.

`python scripts/validate.py` runs the CI checks locally in one pass: Ruff,
MyPy, the import budget, pytest, Bandit, pip-audit (when `uv` is available),
the performance gate and the installed-CLI smoke flows. Skip slow or optional
parts with `--skip-perf`, `--skip-tests`, `--skip-audit`, `--skip-static` or
`--skip-smoke`.

## Baselines

- `scripts/perf_baseline.json` — recorded performance ratios. Update it only
  after a reviewed, intentional change:

  ```sh
  python scripts/perf_check.py --update-baseline
  ```

- `tests/unit/deep_profiling_baseline.json` — recorded deep profiling
  metrics. Regenerate it from the real workloads:

  ```sh
  python scripts/regenerate_deep_profiling_baseline.py
  python scripts/regenerate_deep_profiling_baseline.py --check
  ```

- `scripts/memory_baseline.json` — recorded debug-route memory measurements
  (peak RSS, `tracemalloc` heap and interpreter counts) from the real CLI with
  `--debug-model`. Compare or regenerate with:

  ```sh
  python scripts/bench_debug_route.py --check
  python scripts/bench_debug_route.py --update-baseline
  ```

- `scripts/check_import_budget.py` prints the measured import time; CI records
  it in the job summary.

See [performance.md](performance.md) for the recorded numbers and the rules for
changing a baseline.

## Notes

- Sandbox network tests skip when `bwrap` is unavailable.
- Keep tests passing and do not weaken assertions.
- Async tests use `pytest.mark.asyncio`.
- Reuse `temp_db` and `temp_workspace` from `tests/conftest.py` for temporary
  state, and `monkeypatch` for module-level overrides.
- `tests/unit/test_disabled_command_docs.py` keeps the disabled-command
  documentation in `docs/features.md` and `docs/ui.md` in sync with
  `ui/completion.py`.
