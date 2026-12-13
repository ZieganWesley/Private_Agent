"""Fail if core import time exceeds the configured budget.

The old 2.0 s limit was tuned on one runner: the core import measured roughly
0.8-1.2 s there, so a near-doubling regression still passed.

A budget relative to a bare interpreter start was measured first, but paired
samples ranged from 19x to 69x, far too noisy to gate on without flakes. The limit is therefore absolute at 1.5 s: at least 25% headroom over the slowest
observed import (~1.2 s, including the ARM runner) while a near-doubling
regression now fails. The macOS Intel runner gets a 2.5 s limit because its
startup is slower; it keeps the same near-doubling guard instead of skipping the
check. The median of several runs is used so one slow scheduler slice cannot
flake the gate or mask it.
"""

from __future__ import annotations

import re
import statistics
import subprocess
import sys

IMPORT_CODE = "import cli, agent.runtime, config"
BUDGET_SECONDS = 1.5
# The hosted macOS Intel runner starts Python slower than the Linux runners, so
# it gets its own limit. 2.5 s keeps the same near-doubling guard there without
# skipping the check: a startup regression still fails the gate.
MACOS_BUDGET_SECONDS = 2.5
ATTEMPTS = 5

IMPORT_LINE_RE = re.compile(r"import time:\s+\d+\s*\|\s*([0-9.]+)")


def budget_seconds(platform: str | None = None) -> float:
    """Return the import budget for *platform* (``sys.platform`` by default)."""
    if platform is None:
        platform = sys.platform
    if platform.startswith("darwin"):
        return MACOS_BUDGET_SECONDS
    return BUDGET_SECONDS


def measured_import_seconds(output: str) -> float | None:
    """Return the slowest cumulative import in ``-X importtime`` output.

    ``None`` means the output contained no timing at all, so a budget cannot
    be checked and the caller must fail instead of reading it as zero.
    """
    seconds = [
        float(match.group(1)) / 1_000_000.0
        for line in output.splitlines()
        if (match := IMPORT_LINE_RE.search(line))
    ]
    return max(seconds) if seconds else None


def median_seconds(samples: list[float]) -> float:
    """Return the median of *samples* so one slow run cannot skew a budget."""
    return statistics.median(samples)


def measure_import_seconds(attempts: int = ATTEMPTS) -> float:
    """Return the median slowest cumulative import time for the core import."""
    samples: list[float] = []
    for _ in range(attempts):
        result = subprocess.run(
            [sys.executable, "-X", "importtime", "-c", IMPORT_CODE],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or "core import failed")
        seconds = measured_import_seconds(result.stderr)
        if seconds is None:
            raise RuntimeError("no import timing was produced")
        samples.append(seconds)
    return median_seconds(samples)


def main() -> int:
    try:
        imported = measure_import_seconds()
    except RuntimeError as exc:
        print("Core import failed; the import budget cannot be checked.")
        print(exc)
        return 1
    budget = budget_seconds()
    print(f"import time {imported:.3f}s (budget {budget:.2f}s)")
    if imported > budget:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
