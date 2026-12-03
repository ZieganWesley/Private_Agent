# Performance and Memory

## Design rules

- Lazy imports reduce startup time; heavy modules (RAG, media, skills,
  learning) load on first use.
- Context compaction and hard caps bound memory: history and stored messages
  are trimmed, tool output is truncated.
- Caches are bounded; membership checks use sets and hot paths avoid copies.
- Clients, tasks and temporary state are cleaned up deterministically.

## Measuring

- `python scripts/check_import_budget.py` — core import time must stay within
  the 1.5 s budget (median of five runs); CI fails on a near-doubling
  regression.
- `python scripts/perf_check.py --check` (the default comparison) — compares
  startup import, RAG refresh, scroll render, completion, calculator/tool
  evaluation and sandbox path validation against the recorded ratios in
  `scripts/perf_baseline.json`. Ratios are relative to a calibration workload
  run by the same interpreter, so they are hardware independent.
- `tests/unit/test_deep_profiling.py` — profiles RAG chunking, calculator AST
  evaluation, sandbox path validation and shell-risk evaluation, and compares
  deterministic metrics with `tests/unit/deep_profiling_baseline.json`.
- `python scripts/benchmark_rag.py` — retrieval benchmark (index build, query
  latency, recall@k, mean reciprocal rank); see the README for arguments.
- `python -X importtime`, `cProfile` and `py-spy` for ad-hoc profiles; CI
  uploads an import-time report and flame graph.

## Changing a baseline

Only after a reviewed, intentional change:

```sh
python scripts/perf_check.py --update-baseline
python scripts/regenerate_deep_profiling_baseline.py
```

See [profiling.md](profiling.md) for the recorded hotspots, the indexer
parallelization change, and the deep profiling details.
