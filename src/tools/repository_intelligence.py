"""LangChain tools for repository intelligence and architecture memory.

Every tool resolves the default ``root_path`` to the active workspace root, so
code navigation finds the files the user opened even when the agent process
started in another folder.
"""

from __future__ import annotations

import pathlib
import sqlite3

from langchain_core.tools import tool

from repository_intelligence import (
    AgentMetrics,
    ArchitectureMemory,
    build_repository_graph,
    build_repository_map,
    find_callees,
    find_callers,
    find_definition,
    find_dependencies,
    find_references,
    find_symbol,
    get_repository_graph,
    impact_analysis,
    trace_execution_flow,
    trace_path,
)


def _workspace_root() -> str | None:
    """Return the active workspace root, or ``None`` when it is not configured."""
    try:
        from sandbox import SandboxManager

        root = SandboxManager.get_root_or_none()
    except ImportError, RuntimeError, ValueError:
        return None
    return str(root) if root else None


def _resolve_root(root_path: str) -> str:
    """Resolve ``""`` or ``"."`` to the workspace root, not the process cwd."""
    stripped = str(root_path or "").strip()
    if stripped in {"", "."}:
        return _workspace_root() or "."
    return stripped


def _index_has_symbols(root_path: str) -> bool:
    """Return whether the repository index contains any symbols."""
    index_path = pathlib.Path(root_path) / ".private_agent" / "repo_index.db"
    try:
        if not index_path.is_file():
            return False
        connection = sqlite3.connect(str(index_path))
        try:
            count = connection.execute("SELECT COUNT(*) FROM symbols").fetchone()[0]
        finally:
            connection.close()
    except sqlite3.Error, OSError:
        return False
    return bool(count)


def _missing(what: str, root_path: str) -> str:
    """Explain an empty lookup and how to build or search the index."""
    if not _index_has_symbols(root_path):
        return (
            f"No {what} found in {root_path}. The repository index is not "
            "built yet: run index_repository on that folder first, then retry."
        )
    return (
        f"No {what} found in {root_path}. Check the spelling, or pass "
        "root_path to search another folder."
    )


@tool
def index_repository(root_path: str = ".") -> str:
    """Index a repository into the symbol and dependency store (defaults to the workspace)."""
    from repository_intelligence.indexer import Language, Parser, RepositoryIndex

    if Language is None or Parser is None:
        from ui.console import console
        from utils.optional_dependencies import handle_missing_library

        if not handle_missing_library(
            "tree_sitter", console=console, command="index_repository"
        ):
            return (
                "Repository indexing is optional. Install repository support with "
                "`python -m pip install -e '.[dev]'`."
            )
        from repository_intelligence.indexer import Language, Parser, RepositoryIndex

        if Language is None or Parser is None:
            return (
                "Repository indexing is optional. Install repository support with "
                "`python -m pip install -e '.[dev]'`."
            )

    root_path = _resolve_root(root_path)
    index = RepositoryIndex(root_path=root_path)
    try:
        stats = index.index_repository(root_path, incremental=True)
        summary = (
            f"Indexed {stats['files_indexed']} files "
            f"({stats['files_skipped']} unchanged), "
            f"{stats['symbols_indexed']} symbols in {root_path}."
        )
        if not stats["files_indexed"] and not stats["symbols_indexed"]:
            summary += (
                " No source files were found: check that the folder contains "
                ".py, .js, .ts, .go or .rs files."
            )
        return summary
    finally:
        index.close()


@tool
def find_symbol_tool(name: str, root_path: str = ".") -> str:
    """Find symbols by name in the repository index (defaults to the workspace)."""
    root_path = _resolve_root(root_path)
    results = find_symbol(name, root_path=root_path)
    if not results:
        return _missing(f"symbol named {name!r}", root_path)
    lines = [
        f"{r['kind']} {r['name']} in {r['file']}:{r['start_line']}" for r in results
    ]
    return "\n".join(lines)


@tool
def find_definition_tool(name: str, root_path: str = ".") -> str:
    """Find the definition of a symbol (defaults to the workspace)."""
    root_path = _resolve_root(root_path)
    result = find_definition(name, root_path=root_path)
    if not result:
        return _missing(f"definition for {name!r}", root_path)
    return (
        f"{result['kind']} {result['name']} in {result['file']}:{result['start_line']}"
    )


@tool
def find_references_tool(name: str, root_path: str = ".") -> str:
    """Find references to a symbol (defaults to the workspace)."""
    root_path = _resolve_root(root_path)
    results = find_references(name, root_path=root_path)
    if not results:
        return _missing(f"references to {name!r}", root_path)
    return "\n".join(
        f"{r['kind']} in {r['file']} (from {r['source']})" for r in results
    )


@tool
def find_callers_tool(name: str, root_path: str = ".") -> str:
    """Find callers of a function or method (defaults to the workspace)."""
    root_path = _resolve_root(root_path)
    results = find_callers(name, root_path=root_path)
    if not results:
        return _missing(f"callers of {name!r}", root_path)
    return "\n".join(f"{r['source']} in {r['file']}" for r in results)


@tool
def find_callees_tool(name: str, root_path: str = ".") -> str:
    """Find callees of a function or method (defaults to the workspace)."""
    root_path = _resolve_root(root_path)
    results = find_callees(name, root_path=root_path)
    if not results:
        return _missing(f"callees of {name!r}", root_path)
    return "\n".join(f"{r['target']} in {r['file']}" for r in results)


@tool
def find_dependencies_tool(target: str, root_path: str = ".") -> str:
    """Find imports/dependencies for a file or symbol (defaults to the workspace)."""
    root_path = _resolve_root(root_path)
    results = find_dependencies(target, root_path=root_path)
    if not results:
        return _missing(f"dependencies for {target!r}", root_path)
    return "\n".join(f"{r['target']} ({r['kind']}) in {r['file']}" for r in results)


@tool
def trace_execution_flow_tool(entry: str, root_path: str = ".") -> str:
    """Trace execution flow from an entry symbol (defaults to the workspace)."""
    root_path = _resolve_root(root_path)
    if not _index_has_symbols(root_path):
        return _missing(f"flow from {entry!r}", root_path)
    results = trace_execution_flow(entry, root_path=root_path)
    if not results:
        return _missing(f"flow from {entry!r}", root_path)
    return "\n".join(f"{'  ' * r['depth']}{r['symbol']}" for r in results)


@tool
def build_repository_graph_tool(root_path: str = ".") -> str:
    """Build and return a repository knowledge graph summary (defaults to the workspace)."""
    root_path = _resolve_root(root_path)
    if not _index_has_symbols(root_path):
        return _missing("repository graph", root_path)
    result = build_repository_graph(root_path=root_path)
    return (
        f"Graph: {len(result['nodes'])} nodes, {len(result['edges'])} edges.\n"
        f"{result['mermaid']}"
    )


@tool
def trace_impact_tool(target: str, root_path: str = ".") -> str:
    """Trace impact for a repository symbol or file (defaults to the workspace)."""
    root_path = _resolve_root(root_path)
    results = impact_analysis(target, root_path=root_path)
    if not results:
        return _missing(f"impact for {target!r}", root_path)
    return "\n".join(
        f"{r['node']} (via {r['via']}, depth {r['depth']})" for r in results
    )


@tool
def trace_architectural_path_tool(
    source: str, target: str, root_path: str = "."
) -> str:
    """Trace a path between two repository graph nodes (defaults to the workspace)."""
    root_path = _resolve_root(root_path)
    path = trace_path(source, target, root_path=root_path)
    if not path:
        return _missing(f"path from {source!r} to {target!r}", root_path)
    return " -> ".join(path)


@tool
def get_repository_graph_tool(root_path: str = ".") -> str:
    """Return a Mermaid rendering of the repository graph (defaults to the workspace)."""
    root_path = _resolve_root(root_path)
    if not _index_has_symbols(root_path):
        return _missing("repository graph", root_path)
    return get_repository_graph(root_path=root_path)


@tool
def get_repository_map(root_path: str = ".") -> str:
    """Build a persistent repository map (defaults to the workspace)."""
    root_path = _resolve_root(root_path)
    if not _index_has_symbols(root_path):
        return _missing("repository map", root_path)
    return build_repository_map(root_path=root_path)


@tool
def record_architecture_decision(
    title: str,
    decision: str,
    root_path: str = ".",
    tradeoffs: str = "",
    rejected: str = "",
    constraints: str = "",
) -> str:
    """Record an architectural decision (defaults to the workspace)."""
    root_path = _resolve_root(root_path)
    mem = ArchitectureMemory()
    try:
        rid = mem.record_decision(
            root=root_path,
            title=title,
            decision=decision,
            tradeoffs=tradeoffs,
            rejected=rejected,
            constraints=constraints,
        )
        return f"Recorded architecture decision #{rid}."
    finally:
        mem.close()


@tool
def recall_architecture(query: str = "", root_path: str = ".") -> str:
    """Recall architecture decisions and facts (defaults to the workspace)."""
    root_path = _resolve_root(root_path)
    mem = ArchitectureMemory()
    try:
        results = mem.recall(root=root_path, query=query)
        if not results:
            return "No architecture memory found for this workspace yet."
        lines = []
        for r in results:
            if r["type"] == "decision":
                lines.append(f"Decision: {r['title']} - {r['decision']}")
            else:
                lines.append(f"Fact ({r['kind']}): {r['content']}")
        return "\n".join(lines)
    finally:
        mem.close()


@tool
def get_agent_metrics() -> str:
    """Return an agent health and metrics report."""
    metrics = AgentMetrics()
    try:
        return metrics.health_report()
    finally:
        metrics.close()
