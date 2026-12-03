# Profiling and Performance Notes

## Representative workload
Profiled `RepositoryIndex.index_repository()` over this repository (185 supported
source files, 2,600 symbols) with `cProfile`.

## Hotspots
| Function | Time (s) | Type |
|---|---:|---|
| `sqlite3.Connection.commit` | 0.674 | I/O-bound / storage |
| `RepositoryIndex._walk` | 0.439 | CPU-bound parsing |
| `tree_sitter.Parser.parse` | 0.269 | CPU-bound parsing |
| `sqlite3.Cursor.execute` | 0.240 | I/O-bound / storage |

The tree-sitter parse and AST walk are independent per file and CPU-bound.

## Change
`index_repository()` now collects candidate files, performs database bookkeeping,
then parses all candidate files through `_parse_files_parallel()`. For 8 or more
files on a multi-core machine it uses `ProcessPoolExecutor` with a chunk size of
`max(1, file_count // (cpu_count * 4))`. Smaller batches and single-core or
unavailable multiprocessing fall back to in-process parsing. Results are applied
in input order, preserving prior behavior.

## Before / after
- Before: 1.847 s
- After: 1.145 s
- Improvement: ~0.702 s (about 38%)

The remaining time is dominated by SQLite commits and file I/O.

## Continuous benchmarks
`scripts/perf_check.py` measures the startup import (`import agent.runtime` in a
child process), a RAG refresh over a fixed 300-file corpus, chat scroll/render
over a populated screen, slash-command completion over a large catalogue,
calculator/tool evaluation through the shipped AST evaluator, and sandbox path
validation (allowed and denied paths). Run it with `--check` (the default
comparison) or `--update-baseline`.
Each measurement is reported relative to a fixed pure-Python calibration task
run by the same interpreter (and, for startup, the same task in a child
process), so the ratios are hardware independent. The in-process benchmarks
alternate the calibration workload with an equally sized chunk of benchmark
work and sum both sides, so a slow phase of the machine cancels out instead
of landing on one sample; that keeps scheduling noise well inside the 20%
threshold.

Run the check against the recorded baseline, or record a new one after a
reviewed, intentional change. Recording takes several measurements and keeps
the median, so a single slow phase cannot widen the threshold:

```bash
python scripts/perf_check.py --check
python scripts/perf_check.py --update-baseline
```

The baseline lives in `scripts/perf_baseline.json`; `ratio` and `compare` are
covered by `tests/unit/test_perf_check.py`, which also fails when a compared
benchmark is missing from the recorded baseline.

The gate runs in `.github/workflows/perf.yml` on a weekly schedule and on
demand, and in the `performance` job of `.github/workflows/CI.yml`. See
[PERFORMANCE.md](PERFORMANCE.md) for the measurement list and the rules for
updating a baseline.

## Import budget
`scripts/check_import_budget.py` fails when the core import
(`cli, agent.runtime, config`) exceeds 1.5 s, the median of five runs. The
slowest observed run, including the macOS and ARM runners, is about 1.2 s, so
the gate keeps at least 25% headroom while a near-doubling regression fails.
A budget relative to a bare interpreter start was measured and rejected:
paired ratios ranged from 19x to 69x, too noisy to gate on without flakes.
The budget check and its parsing are covered by
`tests/unit/test_import_budget.py`.

## Deep profiling coverage
`tests/unit/test_deep_profiling.py` profiles the real RAG chunking, calculator
AST evaluation, sandbox path validation and shell-risk evaluation paths with
`cProfile`, checks that the functions owning the work appear in each profile,
and compares the deterministic work metrics (chunk counts and sizes,
evaluation/result counts and allowed/denied path counts) with the recorded
values in `tests/unit/deep_profiling_baseline.json`. Change that file only
when a workload change is intended and reviewed; the tests otherwise fail
with the recorded and current metrics side by side.

Regenerate it from the real workloads instead of editing the JSON by hand:

```bash
python scripts/regenerate_deep_profiling_baseline.py
```

The script re-runs every profiled workload and records the metrics it observes,
so an intended change is captured faithfully. Use `--check` to verify the
committed file is already up to date, or `--output PATH` to write elsewhere.
