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
pytest -q                          # full suite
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
```

## Suites

- `tests/unit/` — configuration, providers, model catalog/selection, RAG routes
  and reranking, tools, UI, permissions, profiling and safety checks.
- `tests/integration/` — the agent runtime session loop, RAG route startup, and
  the PTY smoke/menu/live-input tests that drive the shipped CLI through a
  pseudo-terminal.
- `tests/unit/test_deep_profiling.py` and
  `tests/unit/deep_profiling_baseline.json` — deep RAG/tools/sandbox
  profiling coverage with recorded deterministic metrics.

## CI gates

`.github/workflows/CI.yml` runs:

- `ruff check .` and `ruff format --check .`
- `mypy --ignore-missing-imports src` (report only) and
  `mypy --ignore-missing-imports src/ui src/config` (blocking)
- `python scripts/check_import_budget.py` — core import must stay within 1.5 s
- `pytest -q` — full suite on Linux and macOS runners
- PTY smoke coverage (`tests/integration/test_prod_ui_pty_smoke.py` and menus)
- `bandit -r src -ll` and `pip-audit`
- `python scripts/perf_check.py --check` — performance benchmark gate
  (startup, RAG refresh, scroll render, completion, tool evaluation, sandbox
  validation)

`.github/workflows/perf.yml` runs the performance benchmark gate on a weekly
schedule and on demand.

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
  ```

- `scripts/check_import_budget.py` prints the measured import time; CI records
  it in the job summary.

## Notes

- Sandbox network tests skip when `bwrap` is unavailable.
- Keep tests passing and do not weaken assertions.
- Async tests use `pytest.mark.asyncio`.
- Reuse `temp_db` and `temp_workspace` from `tests/conftest.py` for temporary
  state, and `monkeypatch` for module-level overrides.
