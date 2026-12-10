# Performance Optimization Guide

Ten techniques worth considering when profiling shows a real bottleneck. Treat
each as a hypothesis: measure the same workload before and after, and keep the
tests and error-reporting behavior you rely on.

## 1. Use built-in functions and libraries

Built-ins and the standard library are implemented in C or carefully optimized:

- Prefer `math.sqrt`, `math.log`, `sum`, `min`, `max`, `any`, `all` over
  hand-written Python loops where the same semantics apply.
- Use `collections` (`Counter`, `deque`, `defaultdict`) instead of manual
  bookkeeping.
- Use NumPy/Pandas only where an optional dependency is already acceptable;
  do not add a dependency to speed up one loop.

## 2. Avoid global variables in hot paths

Globals are slower to look up than locals and make state harder to reason
about. Bind the values you need to locals at the top of a function and pass
state explicitly.

## 3. Prefer comprehensions and generators for simple transforms

List comprehensions and generator expressions are usually faster and clearer
than an equivalent `append` loop:

```python
squares = [n * n for n in numbers]
lines = (line.rstrip() for line in lines)
```

Use a generator when the consumer does not need the complete result; this is the
bounded-iteration rule used by the runtime and UI code.

## 4. Avoid unnecessary copies

Copying large structures costs time and memory. Mutate in place when ownership
is clear, and do not mutate caller-owned or shared state merely to save an
allocation. Preserve references and duplicate semantics where callers rely on
them.

## 5. Use sets for membership checks

Lists require a linear scan (`O(n)`) for `x in values`; sets average constant
time (`O(1)`). Account for the construction and memory cost of the set, and only
use one when membership is repeated. Do not trade ordering or duplicate
semantics for speed.

## 6. Pre-allocate when sizes are known

Some structures, including NumPy arrays, benefit from a known size. For Python
lists, `append` is usually as fast as indexing into a pre-filled list; profile
before preferring preallocation, and keep readability.

## 7. Keep exception handling out of hot loops

Raising and catching exceptions is comparatively expensive. Use condition
checks to prevent errors in tight loops, and reserve exceptions for truly
unexpected failures. Do not remove per-item error isolation to make a lint
finding go away; keep failures observable through logging and user-facing
errors.

## 8. Use `itertools` for combinatorial work

`itertools.product`, `permutations`, `combinations` and friends generate
results lazily and avoid manual nested loops and materialized intermediate
lists. The same holds for `groupby` and `chain`.

## 9. Use `bisect` and `heapq` for ordered data

`bisect.insort` and `heapq` avoid re-sorting on every change. Remember that
inserting into a Python list is still linear even when the insertion point is
found logarithmically; use a real heap or balanced structure when the collection
is large.

## 10. Do not recompute constants in loops

Compute an invariant once outside the loop, and cache a function result only
when the inputs are truly constant. Caches must have an explicit bound,
lifetime and invalidation strategy; do not trade bounded memory for unbounded
retention.

## Project-specific rules

Apply these while writing code in this repository (see AGENTS.md):

- Keep heavy imports lazy: import inside functions or behind `__getattr__`
  (RAG, media, skills, learning). The core import must stay inside the 1.5 s
  budget enforced by `scripts/check_import_budget.py`.
- Respect permission modes and workspace boundaries; never bypass the sandbox.
- Add tools through `src/tools` and register them in `AVAILABLE_TOOLS`.
- Keep UI output through `src/ui` facades; do not call `console.print` directly
  in business modules.
- Preserve exception handling; report failures concisely and continue safely.
- Bound in-memory context: trim `chat_history`, compact when the threshold is
  met, and avoid storing unbounded tool output.
- Prefer sets for membership checks and avoid copies in hot paths.
- Prefer bounded queues/deques and explicit cleanup for caches.
- Profile with `python -X importtime` and `cProfile` before optimizing, and
  compare against the recorded baselines with `python scripts/perf_check.py`.
  The gate allows 20% growth; do not update the baseline to hide a regression.
- Run `ulimit -v 2400000 && pytest -q` (Linux) and
  `private-agent --doctor` after changes.
