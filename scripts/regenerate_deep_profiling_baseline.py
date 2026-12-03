"""Regenerate ``tests/unit/deep_profiling_baseline.json`` from the real workloads.

Thin entry point around :mod:`deep_profiling_baseline`; see that module for the
full documentation.  Run from the project root::

    python scripts/regenerate_deep_profiling_baseline.py
"""

from __future__ import annotations

try:
    from . import deep_profiling_baseline as _impl
except ImportError:  # pragma: no cover - direct script execution
    import deep_profiling_baseline as _impl

main = _impl.main
collect_metrics = _impl.collect_metrics
collect_deep_profiling_metrics = _impl.collect_deep_profiling_metrics
write_baseline = _impl.write_baseline
write_deep_profiling_baseline = _impl.write_deep_profiling_baseline
build_baseline = _impl.build_baseline
regenerate_baseline = _impl.regenerate_baseline
update_baseline = _impl.update_baseline
check_baseline = _impl.check_baseline
BASELINE_PATH = _impl.BASELINE_PATH

if __name__ == "__main__":
    raise SystemExit(main())
