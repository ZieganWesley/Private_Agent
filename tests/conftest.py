import contextlib
import importlib.util
import pathlib
import tempfile
from collections import Counter

import pytest

from sandbox import SandboxManager
from tools import get_tool_context

_TEST_CATEGORIES = {
    "test_agent_runtime": "Agent runtime",
    "test_benchmark_rag": "RAG benchmarks",
    "test_chunking": "RAG chunking",
    "test_cli": "CLI",
    "test_code_tasks": "Code tasks",
    "test_compaction": "Context compaction",
    "test_config": "Configuration",
    "test_contracts": "Contracts",
    "test_database": "Database and memory",
    "test_hardware": "Hardware",
    "test_import_budget": "Import budget",
    "test_interactive": "Interactive UX",
    "test_location": "Location and weather",
    "test_media": "Media",
    "test_network": "Network",
    "test_perf_check": "Performance benchmarks",
    "test_project_paths": "Project resources",
    "test_providers": "Model providers",
    "test_rag": "RAG",
    "test_session_stats": "Session statistics",
    "test_skills": "Skills",
    "test_tools": "Tools",
}


def _test_category(nodeid):
    module = nodeid.split("::", 1)[0]
    name = pathlib.Path(module).stem
    return _TEST_CATEGORIES.get(
        name,
        name.removeprefix("test_").replace("_", " ").title() or "Other",
    )


@pytest.hookimpl(trylast=True)
def pytest_terminal_summary(terminalreporter):
    categorized = {}
    completed = {}
    for outcome in ("passed", "skipped", "failed"):
        for report in terminalreporter.stats.get(outcome, []):
            result_outcome = (
                "xfailed"
                if outcome == "skipped" and hasattr(report, "wasxfail")
                else outcome
            )
            previous = completed.get(report.nodeid)
            if (
                previous is None
                or previous["outcome"] != "failed"
                or outcome == "failed"
            ):
                completed[report.nodeid] = {
                    "category": _test_category(report.nodeid),
                    "outcome": result_outcome,
                }
    for result in completed.values():
        counts = categorized.setdefault(result["category"], Counter())
        counts[result["outcome"]] += 1

    totals = Counter(result["outcome"] for result in completed.values())
    terminalreporter.write_sep("=", "Test results by functional category")
    terminalreporter.write_line(
        "Total: {total} | Passed: {passed} | Failed: {failed} | "
        "Skipped: {skipped} | XFailed: {xfailed}".format(
            total=sum(totals.values()),
            passed=totals["passed"],
            failed=totals["failed"],
            skipped=totals["skipped"],
            xfailed=totals["xfailed"],
        )
    )
    for category in sorted(categorized):
        counts = categorized[category]
        terminalreporter.write_line(
            f"{category}: {counts['passed']} passed, {counts['failed']} failed, "
            f"{counts['skipped']} skipped, {counts['xfailed']} xfailed"
        )

    failures = sorted(
        nodeid for nodeid, result in completed.items() if result["outcome"] == "failed"
    )
    if failures:
        terminalreporter.write_sep("!", "Failed tests")
        for nodeid in failures:
            terminalreporter.write_line(nodeid)


@pytest.fixture(autouse=True)
def _guard_repo_root():
    """Fail a test that leaves new files or folders in the repo root.

    Tests must keep workspace writes inside ``tmp_path`` or the sandbox
    workspace. Mock objects used as paths used to create empty
    ``<MagicMock ...>`` folders in the checkout; this guard catches any new
    leak at once and removes empty generated folders so later tests stay clean.
    """
    root = pathlib.Path(__file__).resolve().parents[1]
    before = {entry.name for entry in root.iterdir()}
    yield
    new_entries = sorted({entry.name for entry in root.iterdir()} - before)
    if not new_entries:
        return
    for name in new_entries:
        path = root / name
        if path.is_dir() and name.startswith("<MagicMock"):
            with contextlib.suppress(OSError):
                path.rmdir()
    pytest.fail(f"test left new entries in the repo root: {new_entries}")


@pytest.fixture(autouse=True)
def _restore_workspace_root():
    """Restore the sandbox root after a test that changes it.

    Profiling tests point the root at their own temporary workspace; without
    restoring it, later tests would auto-detect that stale directory as the
    project workspace.
    """
    original = SandboxManager.root_dir
    yield
    SandboxManager.root_dir = original


@pytest.fixture(autouse=True)
def _isolate_provider_state(tmp_path, monkeypatch):
    """Keep the developer's remembered provider out of every test.

    Integration tests otherwise resume whatever provider an earlier test
    persisted into ``~/.config/private_agent``, which made them
    order-dependent and unable to script their own pickers.
    """
    monkeypatch.setenv(
        "PRIVATE_AGENT_PROVIDER_STATE", str(tmp_path / "last_provider.json")
    )


@pytest.fixture
def temp_db():
    with tempfile.NamedTemporaryFile(delete=False, suffix=".db") as temporary_file:
        db_path = temporary_file.name
    get_tool_context().db_path = str(pathlib.Path(db_path).resolve())
    yield db_path
    path = pathlib.Path(db_path)
    if path.exists():
        path.unlink()


@pytest.fixture
def temp_workspace():
    with tempfile.TemporaryDirectory() as temporary_directory:
        original_root = SandboxManager.root_dir
        SandboxManager.set_root(temporary_directory)
        yield pathlib.Path(temporary_directory)
        if original_root is None:
            SandboxManager.root_dir = None
        else:
            SandboxManager.set_root(str(original_root))


def _sandbox_skip_reason():
    from code_tasks import isolation_unavailable_reason

    return isolation_unavailable_reason()


def _media_skip_reason():
    missing = [
        name for name in ("cv2", "PIL") if importlib.util.find_spec(name) is None
    ]
    if missing:
        return f"media extras are not installed (missing {', '.join(missing)})"
    return None


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "requires_sandbox: needs Bubblewrap and prlimit (skipped when missing)",
    )
    config.addinivalue_line(
        "markers",
        "requires_media: needs the media extras (skipped when missing)",
    )


def pytest_collection_modifyitems(config, items):
    checks = {
        "requires_sandbox": _sandbox_skip_reason,
        "requires_media": _media_skip_reason,
    }
    reasons = {name: check() for name, check in checks.items()}
    for item in items:
        for name, reason in reasons.items():
            if reason and item.get_closest_marker(name):
                item.add_marker(pytest.mark.skip(reason=reason))
