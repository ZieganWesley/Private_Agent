# Performance and Memory

## Design rules

- Lazy imports reduce startup time; heavy modules (RAG, media, skills,
  learning) load on first use.
- Context compaction and hard caps bound memory: history and stored messages
  are trimmed, tool output is truncated.
- Caches are bounded; membership checks use sets and hot paths avoid copies.
- Clients, tasks and temporary state are cleaned up deterministically.
- Bounded queues/deques and explicit cleanup for caches.

## Recorded benchmarks

All ratios are hardware independent: each measurement is reported relative to a
fixed pure-Python calibration workload run by the same interpreter (and, for
startup, the same workload in a child process). The in-process benchmarks
alternate the calibration workload with an equally sized chunk of benchmark work
and sum both sides, so a slow phase of the machine cancels out instead of
landing on one sample. Only `ratios` is compared in `scripts/perf_baseline.json`;
`reference_seconds` is context and never gates.

Measured on GitHub Actions `ubuntu-latest` (Ubuntu 26.04, Python 3.14.10)
on 2026-12-06:

| Benchmark | Current CI ratio | Gate baseline | Reference |
|---|---:|---:|---:|
| Startup import (`import agent.runtime`, child process) | 1.5559 | 1.5559 | 0.994 s |
| RAG chunking and indexing (300-file corpus, `rag_refresh`; file reads excluded) | 0.0197 | 0.0197 | 0.012 s |
| Scroll render (populated screen) | 0.0055 | 0.0055 | 0.003 s |
| Completion (large slash catalogue) | 0.0000 | 0.0030 | ~0 s |
| Calculator/tool evaluation | 0.0005 | 0.0005 | ~0 s |
| Sandbox path validation (allowed + denied) | 0.0001 | 0.0001 | ~0 s |
| Keystroke latency (live input repaint) | 0.0034 | 0.0034 | 0.002 s |
| Populated repaint | 0.0034 | 0.0034 | 0.002 s |
| Adaptive power profile (1000 calls) | 1.736 ms | reference only | 1.736 ms |
| Responsive ribbon (150 renders) | 113.457 ms | reference only | 113.457 ms |

Calibration on that run: 0.6012 s in process, 0.6460 s in a child process;
601 offline tokens counted.

Host note: on container filesystems with slow per-file reads (for example,
some overlayfs setups), profiling showed most of `rag_refresh` time in the
benchmark's own `read_text` calls over the 300-file corpus, not in RAG code.
The benchmark now reads the corpus once during setup and times chunking and
indexing only. The `rag_refresh` gate therefore covers chunking and indexing
only; it does not catch extra file reads. The corpus read time is reported in
`reference_seconds` as `rag_corpus_read` and never gates, so a slow host
filesystem stays visible without failing the gate or raising the baseline.
`tests/unit/test_rag_refresh_reads.py` runs the real indexer on a fixed corpus
and checks that each new or changed file gets exactly one content read.

The baseline uses the slower of two consecutive CI runs. The first run
measured UI ratios of `0.0029` and scroll `0.0048`; the second run's
calibration workload was 24% slower and every ratio rose 10-17%. Recording the
second run leaves the gate's fixed 20% growth allowance for runner variance.
The old `0.0021` UI values came from the 2-core Azure reference machine, not a
code regression:
v0.4.2 and the current code measured the same on one machine
(`0.0032 -> 0.0031` and `0.0034 -> 0.0033`).

Related gates:

| Gate | Result | Command |
|---|---|---|
| Core import budget (`cli`, `agent.runtime`, `config`) | 0.870 s of 1.50 s | `python scripts/check_import_budget.py` |
| Full suite | 2159 passed, 17 skipped (unit 104.87 s + integration 185.50 s) | `pytest -q` |
| Deep profiling workloads | 13 compared | `python scripts/regenerate_deep_profiling_baseline.py --check` |
| Repository index (185 files, 2600 symbols) | 1.145 s, was 1.847 s | `python scripts/benchmark_rag.py` |

## Debug-route memory baseline

`scripts/bench_debug_route.py` measures the real shipped CLI through the
`--debug-model` route in headless mode. The model reply is typed on standard
input; the turn loop, tool execution, permissions, SQLite memory and JSON
output stay active. Each scenario runs in a fresh child process with an
isolated `HOME`, workspace and database. Memory is recorded in independent
ways:

- process peaks: `ru_maxrss` and `/proc/self/status` `VmHWM` (kB);
- Python heap: `tracemalloc` peak and current bytes from a separate traced
  run;
- interpreter state: `allocated_blocks` and `modules_loaded` at exit.

Measured on Linux 4.19.0-gvisor x86_64 (2 CPUs, Python 3.14.10) on
2026-12-16:

| Scenario | ru_maxrss / VmHWM | tracemalloc peak | tracemalloc current | allocated blocks | modules | JSON events |
|---|---:|---:|---:|---:|---:|---:|
| `headless_chat` | 222,564 kB | 89,167,324 B | 80,897,758 B | 789,397 | 1504 | 0 |
| `headless_tool` | 223,302 kB | 89,166,992 B | 81,971,425 B | 797,872 | 1524 | 0 |
| `headless_tool_json` | 223,016 kB | 89,168,028 B | 81,972,773 B | 797,891 | 1524 | 4 |

The values are medians of repeated fresh-process runs. `--check` fails when
a functional result changes (exit code, response length, JSON event count)
or a memory metric grows by more than 35%. `--update-baseline` takes the
median of three runs. A full check takes about two minutes because the
tracemalloc pass slows the traced child runs.

## Baseline inventory

| Baseline | File | What it records | Verify |
|---|---|---|---|
| Performance ratios | `scripts/perf_baseline.json` | Startup, RAG chunking and indexing, UI and tool ratios relative to a calibration workload | `python scripts/perf_check.py --check` |
| Deep profiling | `tests/unit/deep_profiling_baseline.json` | Deterministic work counts for RAG, tools and sandbox paths | `python scripts/regenerate_deep_profiling_baseline.py --check` |
| Debug-route memory | `scripts/memory_baseline.json` | Peak RSS, `tracemalloc` heap and interpreter counts from the real CLI debug route | `python scripts/bench_debug_route.py --check` |
| Import budget | measured per run (1.50 s Linux, 2.50 s macOS) | Median seconds to import `cli`, `agent.runtime` and `config` | `python scripts/check_import_budget.py` |

## Measuring

- `python scripts/perf_check.py --check` (the default comparison) compares all
  eight gated ratios against `scripts/perf_baseline.json`: startup import, RAG
  chunking and indexing (`rag_refresh`, file reads excluded), scroll render,
  completion, calculator/tool evaluation, sandbox path validation, keystroke
  latency and populated repaint. The gate fails when a
  ratio grows by more than `GROWTH_LIMIT` (20%). `--check` and the plain run are
  the same comparison, and `--check` cannot be combined with
  `--update-baseline`. Adaptive power and responsive ribbon are measured into
  `reference_seconds` only and never gate.
- `python scripts/check_import_budget.py` — the core import must stay within
  1.5 s (median of five runs); CI fails on a near-doubling regression.
- `tests/unit/test_deep_profiling.py` — profiles RAG chunking, calculator AST
  evaluation, sandbox path validation and shell-risk evaluation, and compares
  deterministic work metrics with `tests/unit/deep_profiling_baseline.json`.
- `python scripts/benchmark_rag.py --documents <folder> --queries <queries.json>
  --top-k 5 --repeats 3` — retrieval benchmark: index build, median and mean
  query latency, mean recall@k and mean reciprocal rank, plus local runtime
  hardware status.
- `python -X importtime`, `cProfile` and `py-spy` for ad-hoc profiles; CI
  uploads an import-time report and a flame graph.

## Import budget

`scripts/check_import_budget.py` imports `cli`, `agent.runtime` and `config` and
fails when the median of five runs exceeds the limit for its platform: 1.5 s on
Linux and 2.5 s on macOS. The slowest observed Linux and ARM run is about 1.2 s,
so the Linux gate keeps at least 25% headroom while a near-doubling regression
fails. The macOS Intel runner starts Python slower, so it gets its own limit with
the same near-doubling guard, and the budget check no longer skips macOS. A
budget relative to a bare
interpreter start was measured and rejected: paired ratios ranged from 19x to 69x,
too noisy to gate on without flakes. CI records the measured seconds in the job
summary, and the parsing of the measurement is covered by
`tests/unit/test_import_budget.py`.

## Deep profiling coverage

`tests/unit/test_deep_profiling.py` profiles the real RAG, tools and sandbox
paths with `cProfile`, checks that the functions owning the work appear in each
profile, and compares the deterministic work metrics with the recorded values in
`tests/unit/deep_profiling_baseline.json`:

| Workload | Work measured |
|---|---|
| `rag_chunking` | Chunk counts and sizes |
| `rag_chunking_strategies` | Chunks per strategy |
| `rag_citations` | Citation lines |
| `rag_indexing` | Indexed documents and chunks |
| `rag_rerank` | Ranking inputs and outputs |
| `rag_retrieval` | Retrieved documents |
| `rag_route_resolution` | Resolved routes |
| `rag_startup` | Startup work |
| `calculator` | AST evaluations and results |
| `tools_hot_paths` | Tool calls and results |
| `shell_risk` | Risk evaluations |
| `sandbox_paths` | Allowed and denied paths |
| `sandbox_advanced` | Advanced sandbox evaluations |

`scripts/regenerate_deep_profiling_baseline.py --check` re-runs every workload
and fails when the committed baseline is missing a workload, empty, or stale, and
prints the compared workload list as evidence. It refuses to compare a subset,
so a silently skipped module cannot pass the gate.

Regenerate it from the real workloads instead of editing the JSON by hand; change
it only when a workload change is intended and reviewed:

```bash
python scripts/regenerate_deep_profiling_baseline.py
python scripts/regenerate_deep_profiling_baseline.py --check
python scripts/regenerate_deep_profiling_baseline.py --output PATH
```

## Recorded hotspots

Profiled `RepositoryIndex.index_repository()` over this repository (185 supported
source files, 2600 symbols) with `cProfile`:

| Function | Time (s) | Type |
|---|---:|---|
| `sqlite3.Connection.commit` | 0.674 | I/O-bound / storage |
| `RepositoryIndex._walk` | 0.439 | CPU-bound parsing |
| `tree_sitter.Parser.parse` | 0.269 | CPU-bound parsing |
| `sqlite3.Cursor.execute` | 0.240 | I/O-bound / storage |

`index_repository()` collects candidate files, performs database bookkeeping, and
parses batches of 8 or more files through `_parse_files_parallel()`. On
free-threaded Python 3.14 (`not sys._is_gil_enabled()`), it uses a bounded
`ThreadPoolExecutor` (up to `min(len(pending), max(2, min(cpu_count, 8)))`) for
multi-core parallelism without process-fork or pickle memory overhead; on
GIL-enabled builds it uses `ProcessPoolExecutor` capped at 8 workers.

Additional memory and concurrency bounds:
- Workspace text and symbol searches (`tools/filesystem.py::_iter_utf8_lines`)
  stream files line-by-line via a generator instead of loading whole files and
  calling `.splitlines()`.
- RAG chunk caching (`rag/indexing.py::_CHUNK_CACHE`) is lock-guarded and
  bounded to 256 files with FIFO eviction.
- Shared runtime/UI state (`SessionStats`, `StatusBar`, `TranscriptModel`) is
  explicitly lock-guarded for free-threaded Python 3.14 safety.

- Before: 1.847 s
- After: 1.145 s
- Improvement: ~0.702 s (about 38%)

The remaining time is dominated by SQLite commits and file I/O. Startup is still
dominated by `langchain_core` and `ollama`; further gains require
dependency-level work.

## Changing a baseline

Only after a reviewed, intentional change, and never to make a gate pass. The
gate allows 20% growth (`GROWTH_LIMIT = 0.20`) and measures changed code on the
same runner before a baseline change is considered:

```bash
python scripts/perf_check.py --update-baseline
python scripts/regenerate_deep_profiling_baseline.py
```

`--update-baseline` takes several measurements and keeps the median, so a single
slow phase cannot widen the threshold; state the measured before/after numbers
and the CI run that produced them when you record it.

The gate runs in `.github/workflows/perf.yml` on a weekly schedule and on demand,
and in the `performance` job of `.github/workflows/CI.yml`.
General optimization techniques (with their measurement rules) live in
[dev_guidelines/optimization_guide.md](dev_guidelines/optimization_guide.md).

## Adaptive Power Management

- **`AdaptivePowerManager` (`src/ui/power_profile.py`)**: Dynamically selects `performance` (`0.05s` poll, `~24 Hz` stream repaint cap, up to `4` workers), `balanced` (`0.15s` poll, `15 Hz` repaint, up to `2` workers), or `powersave` (`0.50s` poll, `4 Hz` repaint cap, `1` worker) based on active modules and idle time (`2s` burst, `15s` warm-idle threshold).
- **Zero-Spin Event Waits**: `InputChannel` uses `self._wake` (`threading.Event`) for pause/resume/stop synchronization, and `interactive._watch_resize` uses `SIGWINCH` signal handlers on POSIX instead of fixed `10 Hz` polling.
- **Informational Benchmarks**: `scripts/perf_check.py` records
  `power_profile_1000_ms` and `ribbon_responsive_150_ms` in
  `reference_seconds`. They are visible in the report but are not compared
  against the baseline, so they cannot fail the performance gate.
