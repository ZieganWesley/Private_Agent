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
PROFILED_WORKLOADS = (
    "rag_chunking",
    "calculator",
    "sandbox_paths",
    "shell_risk",
    "rag_chunking_strategies",
    "rag_retrieval",
    "rag_rerank",
    "rag_citations",
    "rag_indexing",
    "rag_route_resolution",
    "rag_startup",
    "tools_hot_paths",
    "sandbox_advanced",
    "code_task_paths",
)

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

    results = [
        calculate.invoke({"expression": expression}) for expression in expressions
    ]
    texts = [str(result) for result in results]
    return {
        "evaluations": len(results),
        "failures": sum(1 for text in texts if text.startswith("Calculation error")),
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
        "rag_chunking_strategies": _rag_chunking_strategies_metrics(),
        "rag_retrieval": _rag_retrieval_metrics(),
        "rag_rerank": _rag_rerank_metrics(),
        "rag_citations": _rag_citations_metrics(),
        "rag_indexing": _rag_indexing_metrics(),
        "rag_route_resolution": _rag_route_resolution_metrics(),
        "rag_startup": _rag_startup_metrics(),
        "tools_hot_paths": _tools_hot_paths_metrics(),
        "sandbox_advanced": _sandbox_advanced_metrics(),
        "code_task_paths": _code_task_paths_metrics(),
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
    path.write_text(json.dumps(build_baseline(), indent=2) + "\n", encoding="utf-8")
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
        print(f"Baseline format {recorded.get('format')!r} is not {BASELINE_FORMAT}.")
        return 1
    current = collect_metrics()
    missing = [name for name in PROFILED_WORKLOADS if not current.get(name)]
    if set(current) != set(PROFILED_WORKLOADS) or missing:
        print("Deep profiling workloads were skipped or returned no metrics.")
        print(f"missing: {sorted(set(PROFILED_WORKLOADS) - set(current))}")
        print(f"empty:   {missing}")
        return 1
    if recorded.get("metrics") != current:
        print("Deep profiling baseline is out of date.")
        print(f"recorded: {recorded.get('metrics')}")
        print(f"current:  {current}")
        return 1
    print(
        "Deep profiling baseline is up to date "
        f"({len(current)} workloads: {', '.join(sorted(current))})."
    )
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


def _rag_chunking_strategies_metrics() -> dict[str, int]:
    from rag.chunking import ChunkingSettings, split_text

    text = (
        "# Retrieval\n\n" + ("Sentence about indexing and retrieval. " * 8) + "\n\n"
    ) * 30

    chunks = 0
    total_chars = 0
    max_chunk_chars = 0
    for strategy in (
        "fixed",
        "character",
        "word",
        "sentence",
        "paragraph",
        "line",
        "recursive",
        "markdown",
    ):
        settings = ChunkingSettings(
            strategy=strategy,
            chunk_size=220,
            chunk_overlap=40,
            unit="chars",
            min_chunk_chars=0,
        )
        result = split_text(text, settings, extension=".md")
        chunks += len(result)
        total_chars += sum(len(chunk) for chunk in result)
        max_chunk_chars = max(
            max_chunk_chars, max((len(chunk) for chunk in result), default=0)
        )
    return {
        "strategies": 8,
        "chunks": chunks,
        "max_chunk_chars": max_chunk_chars,
        "total_chars": total_chars,
    }


def _rag_retrieval_metrics() -> dict[str, int]:
    from langchain_core.documents import Document

    from rag.retrieval import (
        _dedupe_and_cap,
        _document_key,
        _reciprocal_rank_fusion,
        _tokenize,
    )

    documents = [
        Document(
            page_content=f"document {index} explains retrieval fusion and ranking",
            metadata={"source": f"doc-{index % 7}.md", "chunk": index},
        )
        for index in range(240)
    ]

    token_count = sum(len(_tokenize(document.page_content)) for document in documents)
    unique_keys = len({_document_key(document) for document in documents})
    fused = _reciprocal_rank_fusion(
        (documents[:60], list(reversed(documents[:60]))), 30
    )
    deduped = _dedupe_and_cap(documents + documents[:40], 100)
    return {
        "tokenized_tokens": token_count,
        "unique_keys": unique_keys,
        "fused_count": len(fused),
        "deduped_count": len(deduped),
    }


def _rag_rerank_metrics() -> dict[str, int]:
    from langchain_core.documents import Document

    from rag.rerank import local_cosine_rerank

    class FakeEmbeddings:
        def embed_query(self, query):
            return [1.0, 2.0, 3.0]

        def embed_documents(self, texts):
            return [
                [float((index % 5) + 1), float((index % 7) + 1), float(index % 3 + 1)]
                for index, _text in enumerate(texts)
            ]

    documents = [
        Document(
            page_content=f"candidate document {index}",
            metadata={"source": f"doc-{index}.md"},
        )
        for index in range(120)
    ]

    reranked = local_cosine_rerank(
        "retrieval query", documents, embeddings=FakeEmbeddings()
    )
    return {"documents": len(documents), "reranked": len(reranked)}


def _rag_citations_metrics() -> dict[str, int]:
    from langchain_core.documents import Document

    from rag.citations import format_retrieved_citations

    documents = [
        Document(
            page_content=f"content {index}",
            metadata={
                "source": f"docs/doc-{index % 10}.md",
                "page": index % 4,
                "chunk": index,
            },
        )
        for index in range(150)
    ]

    citations = format_retrieved_citations(documents)
    return {"documents": len(documents), "citations": len(citations)}


def _rag_indexing_metrics() -> dict[str, int]:
    import sqlite3
    import tempfile
    from pathlib import Path

    from rag.indexing import (
        _iter_source_files,
        _read_sqlite_pages,
        _source_fingerprint,
        _sqlite_cell,
        knowledge_base_signature,
    )

    with tempfile.TemporaryDirectory() as corpus_root:
        corpus = Path(corpus_root)
        for index in range(60):
            (corpus / f"doc-{index:03d}.md").write_text(
                f"# Document {index}\n\n" + ("Indexing content. " * 25) + "\n",
                encoding="utf-8",
            )
        signature = knowledge_base_signature(str(corpus))
        source_files = sum(1 for _ in _iter_source_files(corpus))

        database = corpus / "sample.sqlite"
        connection = sqlite3.connect(database)
        connection.execute("CREATE TABLE items (id INTEGER, name TEXT, value REAL)")
        connection.executemany(
            "INSERT INTO items VALUES (?, ?, ?)",
            [(index, f"item-{index}", float(index) / 3) for index in range(40)],
        )
        connection.commit()
        connection.close()

        pages = _read_sqlite_pages(database)
        cells = sum(
            1
            for value in (None, b"abc", "line\nbreak", "x" * 5000)
            for _ in [_sqlite_cell(value)]
        )
        fingerprint = _source_fingerprint(
            corpus / "doc-000.md", (corpus / "doc-000.md").stat()
        )
        return {
            "source_files": source_files,
            "signature_chars": len(signature or ""),
            "sqlite_pages": len(pages),
            "rendered_cells": cells,
            "fingerprint_fields": len(fingerprint),
        }


def _rag_route_resolution_metrics() -> dict[str, int]:
    from types import SimpleNamespace

    from rag.embedding_resolver import embedding_routes, rerank_routes
    from rag.rag_routes import _default_index, runtime_for_online_selection

    runtime = SimpleNamespace(
        name="local",
        base_url="http://localhost:11434",
        embedding_models=("embed-a", "embed-b"),
        records=(
            SimpleNamespace(role="reranker", model_id="rerank-a"),
            SimpleNamespace(role="other", model_id="ignored"),
        ),
    )

    embeddings = embedding_routes([runtime], None)
    reranks = rerank_routes([runtime], None)
    default_index = _default_index(
        embeddings, {"model": "embed-b", "base_url": "http://localhost:11434"}
    )
    online = runtime_for_online_selection(
        {
            "base_url": "http://example:8000",
            "embedding_models": ["online-embed"],
            "rerank_models": ["online-rerank"],
        }
    )
    return {
        "embedding_routes": len(embeddings),
        "rerank_routes": len(reranks),
        "default_index": default_index,
        "online_runtime": 1 if online is not None else 0,
    }


def _rag_startup_metrics() -> dict[str, int]:
    from types import SimpleNamespace

    from rag.rag_startup import _knowledge_base_initializer

    def base_fn(path, **kwargs):
        return (path, kwargs.get("embedding_provider"), kwargs.get("reranker"))

    route = SimpleNamespace(
        label="embedder", model="embed-model", base_url="http://localhost:1"
    )

    initializer = _knowledge_base_initializer(base_fn, route, None)
    result = initializer("docs", index_path="idx", confirm_rebuild=True)
    return {"initializers": 1, "result_items": len(result)}


def _tools_hot_paths_metrics() -> dict[str, int]:
    import tempfile
    from pathlib import Path

    from sandbox import SandboxManager
    from tools import ToolContext, set_tool_context
    from tools.ask_user import ask_user
    from tools.capabilities_tool import enable_capability
    from tools.documents import _escape_pdf_text, _validate_path
    from tools.filesystem import (
        _path_contains_symlink,
        _validate_search_directory,
        _workspace_files,
    )
    from tools.media import _media_access_message
    from tools.memory import read_chat_history_from_sqlite
    from tools.network import (
        _normalize_outbound_url,
        validate_explicit_service_url,
        validate_outbound_url,
    )
    from tools.planner import _format_task
    from tools.repository_intelligence import get_agent_metrics
    from tools.shell import (
        _current_shell_cwd,
        _sandbox_shell_script,
        _workspace_path,
        reset_shell_cwd,
    )
    from tools.web import (
        _extract_url,
        _infer_media_type,
        _media_extension,
        _sanitize_filename,
    )

    set_tool_context(ToolContext(db_path=":memory:"))
    with tempfile.TemporaryDirectory() as root_name:
        root = Path(root_name)
        SandboxManager.set_root(str(root))
        (root / "nested").mkdir()
        (root / "nested" / "file.txt").write_text("profile", encoding="utf-8")

        calls = 0
        calls += 1
        assert _path_contains_symlink("nested/file.txt") is False
        calls += 1
        _validate_search_directory(".")
        calls += 1
        files = list(_workspace_files(root, root))
        calls += 1
        url = validate_outbound_url("https://example.com/path?q=1")
        calls += 1
        _normalize_outbound_url(url)
        calls += 1
        validate_explicit_service_url("https://example.com", {"https"})
        calls += 1
        _sanitize_filename("A B/C?.txt")
        calls += 1
        _infer_media_type("find a cat image")
        calls += 1
        _extract_url("see https://example.com/a.png")
        calls += 1
        _media_extension("image", "https://example.com/a.png")
        calls += 1
        _validate_path("out.pdf")
        calls += 1
        _escape_pdf_text("a\nb (c)")
        calls += 1
        read_chat_history_from_sqlite.invoke({"limit": 5})
        calls += 1
        _format_task({"id": "1", "title": "Profile", "status": "pending", "steps": []})
        calls += 1
        enable_capability.invoke({"name": "unknown-capability"})
        calls += 1
        get_agent_metrics.invoke({})
        calls += 1
        reset_shell_cwd()
        calls += 1
        _workspace_path(SandboxManager.get_root())
        calls += 1
        _current_shell_cwd(SandboxManager.get_root())
        calls += 1
        _sandbox_shell_script("echo profile", SandboxManager.get_root())
        calls += 1
        _media_access_message("camera")
        calls += 1
        ask_user.invoke({"question": "profile question", "options": ["yes", "no"]})
        return {"tool_calls": calls, "workspace_files": len(files)}


def _sandbox_advanced_metrics() -> dict[str, int]:
    import tempfile
    from pathlib import Path

    from sandbox import SandboxManager
    from sandbox.linux import (
        _is_risky_simple_command,
        _program_and_args,
        _short_flags,
        _split_commands,
        _tokenize_shell_command,
        create_hitl_snapshot,
        evaluate_shell_command,
        requires_shell_interpreter,
        shell_command_programs,
    )

    with tempfile.TemporaryDirectory() as root_name:
        root = Path(root_name)
        SandboxManager.set_root(str(root))
        target = root / "target.txt"
        target.write_text("profile", encoding="utf-8")

        commands = [
            "python script.py --input data.txt",
            "rm -rf /tmp/private-agent-cache",
            "bash -c 'echo $HOME && ls /usr'",
            "cp ./build/app /usr/local/bin/app",
            "echo safe > /dev/null",
        ] * 40

        snapshot = create_hitl_snapshot(target)
        tokenized = sum(len(_tokenize_shell_command(command)) for command in commands)
        split = sum(
            len(_split_commands(_tokenize_shell_command(command))[0])
            for command in commands
        )
        programs = sum(len(shell_command_programs(command)) for command in commands)
        risky = sum(1 for command in commands if evaluate_shell_command(command))
        shell = sum(1 for command in commands if requires_shell_interpreter(command))
        program, args = _program_and_args(["rm", "-rf", "/tmp/cache"])
        flags = _short_flags(["-rf", "--force"])
        risky_simple = 1 if _is_risky_simple_command(program, args) else 0
        from tools.shell import run_shell_command

        shell_result = run_shell_command.invoke({"command": "printf profile"})
        return {
            "commands": len(commands),
            "tokenized_tokens": tokenized,
            "split_groups": split,
            "programs": programs,
            "risky": risky,
            "shell_interpreters": shell,
            "snapshot_created": 1 if snapshot is not None else 0,
            "parsed_args": len(args),
            "short_flags": len(flags),
            "risky_simple": risky_simple,
            "shell_result_chars": len(shell_result),
        }


if __name__ == "__main__":
    raise SystemExit(main())


def _code_task_paths_metrics() -> dict[str, int]:
    import tempfile
    from pathlib import Path

    from code_tasks import _copy_ignore, _project_files, _slug, is_code_task_request

    requests = [
        "implement a new feature",
        "fix the bug in parser",
        "refactor module",
        "write unit tests",
        "hello world",
    ] * 40

    with tempfile.TemporaryDirectory() as root_name:
        root = Path(root_name)
        (root / "src").mkdir()
        (root / "src" / "main.py").write_text("print('hi')", encoding="utf-8")
        (root / "tests").mkdir()
        (root / "tests" / "test_main.py").write_text(
            "def test_x(): pass", encoding="utf-8"
        )
        (root / ".env").write_text("SECRET=1", encoding="utf-8")
        (root / "__pycache__").mkdir()
        (root / "__pycache__" / "x.pyc").write_text("", encoding="utf-8")

        slugs = [_slug(text) for text in requests]
        code_task_requests = sum(1 for text in requests if is_code_task_request(text))
        ignored = _copy_ignore(
            str(root), ["__pycache__", ".git", ".env", "src", "tests"]
        )
        project_files = list(_project_files(root))

    return {
        "requests": len(requests),
        "slugs": len(slugs),
        "code_task_requests": code_task_requests,
        "ignored_entries": len(ignored),
        "project_files": len(project_files),
    }
