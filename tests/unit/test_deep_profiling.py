"""Repeatable profiling coverage for real RAG, tool, and sandbox hot paths.

These tests exercise the production implementations rather than trivial
wrappers.  Each profile is checked for the functions that actually own the
work, and the concrete work metrics (chunk counts and sizes, evaluation and
result counts, allowed/denied path counts) are compared with the recorded
values in ``deep_profiling_baseline.json`` instead of only being asserted as
non-zero.
"""

from __future__ import annotations

import cProfile
import io
import json
import pstats
import tempfile
from pathlib import Path

BASELINE_PATH = Path(__file__).with_name("deep_profiling_baseline.json")
BASELINE_FORMAT = 1
PROFILED_WORKLOADS = ("rag_chunking", "calculator", "sandbox_paths", "shell_risk")


def _profile(callable_):
    """Profile *callable_* and return ``(result, profile_text)``."""
    profiler = cProfile.Profile()
    profiler.enable()
    try:
        result = callable_()
    finally:
        profiler.disable()
    stream = io.StringIO()
    stats = pstats.Stats(profiler, stream=stream)
    stats.sort_stats("tottime")
    stats.print_stats(15)
    return result, stream.getvalue()


def _profile_contains(profile: str, *names: str) -> bool:
    lowered = profile.lower()
    return any(name.lower() in lowered for name in names)


def _load_baseline() -> dict:
    return json.loads(BASELINE_PATH.read_text(encoding="utf-8"))


def _assert_metrics(section: str, metrics: dict[str, int]) -> None:
    recorded = _load_baseline()["metrics"][section]
    assert metrics == recorded, (
        f"{section} work metrics changed from the recorded baseline.\n"
        f"recorded: {recorded}\n"
        f"current:  {metrics}\n"
        "Review the change; if it is intended, regenerate "
        f"tests/unit/{BASELINE_PATH.name} with "
        "`python scripts/regenerate_deep_profiling_baseline.py`."
    )


def test_baseline_covers_every_profiled_workload():
    baseline = _load_baseline()

    assert baseline["format"] == BASELINE_FORMAT
    assert set(baseline["metrics"]) == set(PROFILED_WORKLOADS)
    for section, metrics in baseline["metrics"].items():
        assert metrics, section
        for name, value in metrics.items():
            assert isinstance(value, int) and value >= 0, f"{section}.{name}"


def test_profile_rag_chunking_hot_path():
    """Profile real markdown chunking over a sizeable document corpus."""
    from rag.indexing import _split_into_chunks, knowledge_base_signature

    section = (
        "## Retrieval\n\n"
        "This section explains indexing, chunking, embeddings, and reranking "
        "for a local-first retrieval pipeline. " * 4
    )
    text = ("# Knowledge Base\n\n" + section + "\n\n") * 120

    with tempfile.TemporaryDirectory() as corpus_root:
        corpus = Path(corpus_root)
        for index in range(80):
            (corpus / f"doc-{index:03d}.md").write_text(
                f"# Document {index}\n\n{text[:4000]}\n", encoding="utf-8"
            )
        signature = knowledge_base_signature(str(corpus))

    result, profile = _profile(lambda: _split_into_chunks(text, extension=".md"))

    assert isinstance(signature, str) and signature
    chunks = result
    assert isinstance(chunks, list)
    assert all(isinstance(chunk, str) and chunk.strip() for chunk in chunks)
    _assert_metrics(
        "rag_chunking",
        {
            "chunk_count": len(chunks),
            "min_chunk_chars": min(len(chunk) for chunk in chunks),
            "max_chunk_chars": max(len(chunk) for chunk in chunks),
            "total_chars": sum(len(chunk) for chunk in chunks),
        },
    )
    assert "function calls" in profile
    assert _profile_contains(profile, "_split_into_chunks", "split_text", "rag")


def test_profile_tool_calculation_hot_path():
    """Profile the calculator's AST evaluator across varied expressions."""
    from tools.calculator import calculate

    expressions = []
    for index in range(1000):
        expressions.append(f"sqrt({index + 1}) + {index} * 2 - {index % 7}")
        expressions.append(f"round(sin({index}) + cos({index}), 4)")
        expressions.append(f"abs({index - 500}) + ceil(log({index + 2}))")

    results, profile = _profile(
        lambda: [
            calculate.invoke({"expression": expression}) for expression in expressions
        ]
    )

    texts = [str(result) for result in results]
    assert len(results) == len(expressions)
    assert all(texts)
    _assert_metrics(
        "calculator",
        {
            "evaluations": len(results),
            "failures": sum(
                1 for text in texts if text.startswith("Calculation error")
            ),
            "total_result_chars": sum(len(text) for text in texts),
        },
    )
    assert "function calls" in profile
    assert _profile_contains(profile, "calculate", "_eval", "ast")


def test_profile_sandbox_path_validation_hot_path():
    """Profile real workspace-bound path validation, allowed and denied."""
    from sandbox import SandboxManager

    with tempfile.TemporaryDirectory() as root:
        SandboxManager.set_root(root)
        root_path = SandboxManager.get_root()

        def workload():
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
            return allowed, denied

        result, profile = _profile(workload)

    allowed, denied = result
    _assert_metrics("sandbox_paths", {"allowed": allowed, "denied": denied})
    assert "function calls" in profile
    assert _profile_contains(profile, "validate_path", "SandboxManager", "sandbox")


def test_profile_shell_risk_evaluation_hot_path():
    """Profile the sandbox shell-risk evaluator on realistic command lines."""
    from sandbox.linux import evaluate_shell_command, requires_shell_interpreter

    commands = [
        "python script.py --input data.txt",
        "rm -rf /tmp/private-agent-cache",
        "bash -c 'echo $HOME && ls /usr'",
        "cp ./build/app /usr/local/bin/app",
        "find . -name '*.py' -delete",
        "echo safe > /dev/null",
    ] * 200

    def workload():
        risky = sum(1 for command in commands if evaluate_shell_command(command))
        shell = sum(1 for command in commands if requires_shell_interpreter(command))
        return risky, shell

    result, profile = _profile(workload)

    risky, shell = result
    _assert_metrics(
        "shell_risk",
        {"commands": len(commands), "risky": risky, "shell": shell},
    )
    assert "function calls" in profile
    assert _profile_contains(
        profile, "evaluate_shell_command", "requires_shell_interpreter"
    )


# ---------------------------------------------------------------------------
# Programmatic regeneration helpers (kept here so callers can reach them from
# the test module as well as from ``scripts.deep_profiling_baseline``).
# ---------------------------------------------------------------------------


def regenerate_deep_profiling_baseline(path=BASELINE_PATH):
    """Regenerate the baseline JSON at *path* from the real workloads."""
    from scripts.deep_profiling_baseline import write_baseline

    return write_baseline(path)


def update_deep_profiling_baseline(path=BASELINE_PATH):
    return regenerate_deep_profiling_baseline(path)


def collect_deep_profiling_metrics():
    from scripts.deep_profiling_baseline import collect_metrics

    return collect_metrics()


# Common aliases so callers need not guess the exact name.
regenerate = regenerate_deep_profiling_baseline
update = update_deep_profiling_baseline
regenerate_baseline = regenerate_deep_profiling_baseline
update_baseline = update_deep_profiling_baseline
collect_metrics = collect_deep_profiling_metrics
compute_metrics = collect_deep_profiling_metrics
