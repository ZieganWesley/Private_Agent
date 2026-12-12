"""Run the scripted agent behaviour suite.

The cases live in ``tests/agent_eval`` and use scripted tools only, so this
runs offline and needs no model server.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

EVAL_DIR = Path("tests") / "agent_eval"


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    print("Agent behaviour eval")
    print(f"Cases: {EVAL_DIR.as_posix()}")
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            EVAL_DIR.as_posix(),
            "-q",
            "-p",
            "no:cacheprovider",
        ],
        cwd=root,
        check=False,
    )
    if completed.returncode == 0:
        print("RESULT: all agent behaviour cases passed")
    else:
        print("RESULT: agent behaviour cases failed")
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
