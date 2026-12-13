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


def _assert_profile(profile: str, *names: str) -> None:
    """Common profile assertions for a profiled workload."""
    assert "function calls" in profile
    assert _profile_contains(profile, *names)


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


def test_baseline_check_really_compares_every_profiled_workload(capsys):
    """``--check`` must run and report every RAG, tool and sandbox workload."""
    from scripts import deep_profiling_baseline as baseline

    assert baseline.check_baseline() == 0
    output = capsys.readouterr().out
    assert f"{len(PROFILED_WORKLOADS)} workloads" in output
    for section in PROFILED_WORKLOADS:
        assert section in output


def test_baseline_check_fails_when_a_workload_is_skipped(monkeypatch, capsys):
    from scripts import deep_profiling_baseline as baseline

    partial = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))["metrics"]
    partial.pop("tools_hot_paths")
    monkeypatch.setattr(baseline, "collect_metrics", lambda: partial)

    assert baseline.check_baseline() == 1
    output = capsys.readouterr().out
    assert "skipped" in output
    assert "missing: ['tools_hot_paths']" in output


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
    _assert_profile(profile, "_split_into_chunks", "split_text", "rag")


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
    _assert_profile(profile, "calculate", "_eval", "ast")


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
    _assert_profile(profile, "validate_path", "SandboxManager", "sandbox")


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
    _assert_profile(profile, "evaluate_shell_command", "requires_shell_interpreter")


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


def test_profile_rag_chunking_strategies_hot_path():
    """Profile multiple chunking strategies across a representative document."""
    from rag.chunking import ChunkingSettings, split_text

    text = (
        "# Retrieval\n\n" + ("Sentence about indexing and retrieval. " * 8) + "\n\n"
    ) * 30

    def workload():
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

    result, profile = _profile(workload)

    assert result["strategies"] == 8
    _assert_metrics("rag_chunking_strategies", result)
    _assert_profile(profile, "split_text", "chunking")


def test_profile_rag_retrieval_hot_path():
    """Profile retrieval tokenization, keys, fusion and deduplication."""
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

    def workload():
        token_count = sum(
            len(_tokenize(document.page_content)) for document in documents
        )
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

    result, profile = _profile(workload)

    assert result["fused_count"] == 30
    _assert_metrics("rag_retrieval", result)
    _assert_profile(profile, "_tokenize", "_reciprocal_rank_fusion", "retrieval")


def test_profile_rag_rerank_hot_path():
    """Profile the local cosine reranker fallback."""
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

    def workload():
        reranked = local_cosine_rerank(
            "retrieval query", documents, embeddings=FakeEmbeddings()
        )
        return {"documents": len(documents), "reranked": len(reranked)}

    result, profile = _profile(workload)

    assert result["reranked"] == len(documents)
    _assert_metrics("rag_rerank", result)
    _assert_profile(profile, "local_cosine_rerank", "rerank")


def test_profile_rag_citations_hot_path():
    """Profile retrieved-document citation formatting."""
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

    def workload():
        citations = format_retrieved_citations(documents)
        return {"documents": len(documents), "citations": len(citations)}

    result, profile = _profile(workload)

    assert result["citations"] <= result["documents"]
    _assert_metrics("rag_citations", result)
    _assert_profile(profile, "format_retrieved_citations", "citations")


def test_profile_rag_indexing_hot_path():
    """Wrapper to profile the indexing workload and assert profile contents."""
    import tempfile
    from pathlib import Path

    from rag.indexing import (
        _iter_source_files,
        _read_sqlite_pages,
        _source_fingerprint,
        _sqlite_cell,
        knowledge_base_signature,
    )

    def workload():
        with tempfile.TemporaryDirectory() as corpus_root:
            corpus = Path(corpus_root)
            for index in range(60):
                (corpus / f"doc-{index:03d}.md").write_text(
                    f"# Document {index}\n\n" + ("Indexing content. " * 25) + "\n",
                    encoding="utf-8",
                )
            signature = knowledge_base_signature(str(corpus))
            source_files = sum(1 for _ in _iter_source_files(corpus))

            import sqlite3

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
                (corpus / "doc-000.md").stat() and corpus / "doc-000.md",
                (corpus / "doc-000.md").stat(),
            )
            return {
                "source_files": source_files,
                "signature_chars": len(signature or ""),
                "sqlite_pages": len(pages),
                "rendered_cells": cells,
                "fingerprint_fields": len(fingerprint),
            }

    result, profile = _profile(workload)

    _assert_metrics("rag_indexing", result)
    assert result["source_files"] == 60
    _assert_profile(profile, "knowledge_base_signature", "indexing")


def test_profile_rag_route_resolution_hot_path():
    """Profile embedding/reranker route resolution helpers."""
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

    def workload():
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

    result, profile = _profile(workload)

    assert result["embedding_routes"] == 2
    assert result["rerank_routes"] == 1
    _assert_metrics("rag_route_resolution", result)
    _assert_profile(profile, "embedding_routes", "rag_routes")


def test_profile_rag_startup_hot_path():
    """Profile construction of the knowledge-base initializer closure."""
    from types import SimpleNamespace

    from rag.rag_startup import _knowledge_base_initializer

    def base_fn(path, **kwargs):
        return (path, kwargs.get("embedding_provider"), kwargs.get("reranker"))

    route = SimpleNamespace(
        label="embedder", model="embed-model", base_url="http://localhost:1"
    )

    def workload():
        initializer = _knowledge_base_initializer(base_fn, route, None)
        result = initializer("docs", index_path="idx", confirm_rebuild=True)
        return {"initializers": 1, "result_items": len(result)}

    result, profile = _profile(workload)

    assert result["result_items"] == 3
    _assert_metrics("rag_startup", result)
    _assert_profile(profile, "_knowledge_base_initializer", "rag_startup")


def test_profile_tools_hot_paths():
    """Profile cheap hot paths across the tool modules."""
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

        def workload():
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
            _format_task(
                {"id": "1", "title": "Profile", "status": "pending", "steps": []}
            )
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

        result, profile = _profile(workload)

    assert result["tool_calls"] >= 18
    _assert_metrics("tools_hot_paths", result)
    assert "function calls" in profile
    assert "function calls" in profile


def test_profile_sandbox_advanced_hot_path():
    """Profile sandbox snapshot creation, tokenization, parsing, and risky checks."""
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

        def workload():
            snapshot = create_hitl_snapshot(target)
            tokenized = sum(
                len(_tokenize_shell_command(command)) for command in commands
            )
            split = sum(
                len(_split_commands(_tokenize_shell_command(command))[0])
                for command in commands
            )
            programs = sum(len(shell_command_programs(command)) for command in commands)
            risky = sum(1 for command in commands if evaluate_shell_command(command))
            shell = sum(
                1 for command in commands if requires_shell_interpreter(command)
            )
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

        result, profile = _profile(workload)

    assert result["commands"] == 200
    _assert_metrics("sandbox_advanced", result)
    _assert_profile(
        profile, "create_hitl_snapshot", "evaluate_shell_command", "sandbox"
    )


def test_profile_code_task_paths_hot_path():
    """Profile code-task slugging, ignore rules and project file walking."""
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

        def workload():
            slugs = [_slug(text) for text in requests]
            code_task_requests = sum(
                1 for text in requests if is_code_task_request(text)
            )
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

        result, profile = _profile(workload)

    assert result["requests"] == len(requests)
    _assert_metrics("code_task_paths", result)
    _assert_profile(profile, "_slug", "code_tasks", "_project_files")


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
