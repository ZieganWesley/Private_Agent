"""Regenerate ``tests/unit/deep_profiling_baseline.json`` from the real workloads.

The deep profiling tests in ``tests/unit/test_deep_profiling.py`` profile the
real RAG, tool, sandbox and shell-risk code paths and compare their
deterministic work metrics (chunk counts and sizes, evaluation/result counts,
allowed/denied path counts) against this recorded baseline.  Editing the JSON
by hand risks recording a number that the workloads never actually produce; this
module re-runs every workload and writes the metrics it observes, so an
intended workload change is recorded faithfully instead.

Usage::

    python scripts/regenerate_deep_profiling_baseline.py
    python scripts/regenerate_deep_profiling_baseline.py --check
    python scripts/regenerate_deep_profiling_baseline.py --output PATH
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

BASELINE_PATH = ROOT / "tests" / "unit" / "deep_profiling_baseline.json"
BASELINE_FORMAT = 1
PROFILED_WORKLOADS = ("rag_chunking", "calculator", "sandbox_paths", "shell_risk")

_DESCRIPTION = (
    "Deterministic work metrics recorded by the deep profiling tests. Each test "
    "profiles the real RAG, tool and sandbox code paths and compares these "
    "counts and sizes, so a behaviour or workload change is reviewed instead of "
    "silently drifting."
)


def _rag_chunking_metrics() -> dict[str, int]:
    from pathlib import Path as _Path

    from rag.indexing import _split_into_chunks, knowledge_base_signature

    section = (
        "## Retrieval\n\n"
        "This section explains indexing, chunking, embeddings, and reranking "
        "for a local-first retrieval pipeline. " * 4
    )
    text = ("# Knowledge Base\n\n" + section + "\n\n") * 120

    with tempfile.TemporaryDirectory() as corpus_root:
        corpus = _Path(corpus_root)
        for index in range(80):
            (corpus / f"doc-{index:03d}.md").write_text(
                f"# Document {index}\n\n{text[:4000]}\n", encoding="utf-8"
            )
        knowledge_base_signature(str(corpus))

    chunks = _split_into_chunks(text, extension=".md")
    return {
        "chunk_count": len(chunks),
        "max_chunk_chars": max(len(chunk) for chunk in chunks),
        "min_chunk_chars": min(len(chunk) for chunk in chunks),
        "total_chars": sum(len(chunk) for chunk in chunks),
    }


def _calculator_metrics() -> dict[str, int]:
    from tools.calculator import calculate

    expressions = []
    for index in range(1000):
        expressions.append(f"sqrt({index + 1}) + {index} * 2 - {index % 7}")
        expressions.append(f"round(sin({index}) + cos({index}), 4)")
        expressions.append(f"abs({index - 500}) + ceil(log({index + 2}))")

    results = [calculate.invoke({"expression": expression}) for expression in expressions]
    texts = [str(result) for result in results]
    return {
        "evaluations": len(results),
        "failures": sum(
            1 for text in texts if text.startswith("Calculation error")
        ),
        "total_result_chars": sum(len(text) for text in texts),
    }


def _sandbox_path_metrics() -> dict[str, int]:
    from sandbox import SandboxManager

    with tempfile.TemporaryDirectory() as root:
        SandboxManager.set_root(root)
        root_path = SandboxManager.get_root()

        allowed = 0
        denied = 0
        for index in range(1000):
            try:
                resolved = SandboxManager.validate_path(f"nested/file-{index}.txt")
                assert str(resolved).startswith(str(root_path))
                allowed += 1
            except PermissionError:
                denied += 1
        for index in range(250):
            try:
                SandboxManager.validate_path(f"/etc/private-agent-{index}.txt")
            except PermissionError:
                denied += 1

    return {"allowed": allowed, "denied": denied}


def _shell_risk_metrics() -> dict[str, int]:
    from sandbox.linux import evaluate_shell_command, requires_shell_interpreter

    commands = [
        "python script.py --input data.txt",
        "rm -rf /tmp/private-agent-cache",
        "bash -c 'echo $HOME && ls /usr'",
        "cp ./build/app /usr/local/bin/app",
        "find . -name '*.py' -delete",
        "echo safe > /dev/null",
    ] * 200

    risky = sum(1 for command in commands if evaluate_shell_command(command))
    shell = sum(1 for command in commands if requires_shell_interpreter(command))
    return {"commands": len(commands), "risky": risky, "shell": shell}


def collect_metrics() -> dict[str, dict[str, int]]:
    """Run every profiled workload and return its deterministic metrics."""
    return {
        "rag_chunking": _rag_chunking_metrics(),
        "calculator": _calculator_metrics(),
        "sandbox_paths": _sandbox_path_metrics(),
        "shell_risk": _shell_risk_metrics(),
    }


# Aliases covering the names callers are likely to reach for.
collect_deep_profiling_metrics = collect_metrics
compute_metrics = collect_metrics
compute_deep_profiling_metrics = collect_metrics


def build_baseline() -> dict[str, Any]:
    """Assemble the full baseline document from the collected metrics."""
    return {
        "description": _DESCRIPTION,
        "format": BASELINE_FORMAT,
        "metrics": collect_metrics(),
    }


build_deep_profiling_baseline = build_baseline
generate_baseline = build_baseline
regenerate_baseline = build_baseline


def write_baseline(path: Path | str = BASELINE_PATH) -> Path:
    """Write the regenerated baseline to *path* and return the path."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(build_baseline(), indent=2) + "\n", encoding="utf-8"
    )
    return path


write_deep_profiling_baseline = write_baseline
update_baseline = write_baseline
regenerate = write_baseline
update = write_baseline


def check_baseline(path: Path | str = BASELINE_PATH) -> int:
    """Return 0 when *path* already matches the regenerated metrics."""
    path = Path(path)
    try:
        recorded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"No usable baseline at {path} ({exc}).")
        return 1
    if recorded.get("format") != BASELINE_FORMAT:
        print(
            f"Baseline format {recorded.get('format')!r} is not {BASELINE_FORMAT}."
        )
        return 1
    current = collect_metrics()
    if recorded.get("metrics") != current:
        print("Deep profiling baseline is out of date.")
        print(f"recorded: {recorded.get('metrics')}")
        print(f"current:  {current}")
        return 1
    print("Deep profiling baseline is up to date.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=BASELINE_PATH,
        help="path to write the regenerated baseline to (default: the committed file)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify the baseline matches the regenerated metrics instead of writing",
    )
    parser.add_argument(
        "--update-baseline",
        action="store_true",
        help="regenerate and write the baseline (default behaviour)",
    )
    arguments = parser.parse_args(argv)

    if arguments.check:
        return check_baseline(arguments.output)

    written = write_baseline(arguments.output)
    print(f"Wrote deep profiling baseline to {written}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
