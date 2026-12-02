"""Fail if core import time exceeds the configured budget."""

from __future__ import annotations

import re
import subprocess
import sys


def main() -> int:
    budget = 2.0
    result = subprocess.run(
        [sys.executable, "-X", "importtime", "-c", "import cli, agent.runtime, config"],
        capture_output=True,
        text=True,
    )
    output = result.stderr
    total = 0.0
    for line in output.splitlines():
        match = re.search(r"import time:\s+\d+\s*\|\s*([0-9.]+)", line)
        if match:
            total = max(total, float(match.group(1)) / 1_000_000.0)
    print(f"import time {total:.3f}s (budget {budget:.1f}s)")
    if total > budget:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
