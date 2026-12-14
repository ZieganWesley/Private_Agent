"""Tests for persisted tool-call records (issue #119)."""

from agent.memory_context import _build_startup_memory_context
from agent.tool_history import record_tool_call, summarize_tool_result
from database import PersistentMemory


def test_tool_call_rows_are_saved_and_read_back(tmp_path):
    memory = PersistentMemory(db_path=str(tmp_path / "memory.db"))
    try:
        row_id = memory.save_tool_call(
            "session-1",
            "turn-1",
            "read_local_file",
            '{"file_path": "README.md"}',
            "# Sample\n[read_local_file: lines 1-1 of 1 total]",
        )

        rows = memory.get_tool_calls("session-1")

        assert row_id == rows[0]["id"]
        assert rows[0]["tool_name"] == "read_local_file"
        assert rows[0]["arguments"] == '{"file_path": "README.md"}'
        assert rows[0]["status"] == "ok"
        assert rows[0]["turn_id"] == "turn-1"
    finally:
        memory.close()


def test_tool_call_rows_record_errors_and_sessions_separately(tmp_path):
    memory = PersistentMemory(db_path=str(tmp_path / "memory.db"))
    try:
        memory.save_tool_call("session-1", "turn-1", "find_symbol", "{}", "x", ok=False)
        memory.save_tool_call("session-2", "turn-2", "find_symbol", "{}", "y")

        errors = memory.get_tool_calls("session-1")

        assert [row["status"] for row in errors] == ["error"]
        assert len(memory.get_tool_calls("session-2")) == 1
        assert memory.get_tool_calls("") == []
    finally:
        memory.close()


def test_summarize_tool_result_marks_truncation():
    summary = summarize_tool_result("x" * 40, limit=10)

    assert summary.startswith("x" * 10)
    assert "[truncated: showing 10 of 40 characters]" in summary
    assert summarize_tool_result("short", limit=10) == "short"


def test_resumed_context_includes_recent_tool_calls(tmp_path):
    memory = PersistentMemory(db_path=str(tmp_path / "memory.db"))
    try:
        memory.save_tool_call(
            "session-1",
            "turn-1",
            "index_documents",
            '{"directory": "docs"}',
            "Indexed 1 chunk(s) from 'docs' for document search.",
        )
        memory.save_tool_call(
            "session-1",
            "turn-1",
            "search_documents",
            '{"query": "deploy"}',
            "[1] docs/runbook.md\n" + "y" * 5000,
        )

        context = _build_startup_memory_context(
            memory,
            None,
            exclude_session_id="session-1",
            session_id="session-1",
        )

        assert "Recent tool calls in this session" in context
        assert '- index_documents({"directory": "docs"})' in context
        assert '- search_documents({"query": "deploy"})' in context
        assert "[1] docs/runbook.md" in context
        assert " ..." in context
        assert len(context) < 4000
    finally:
        memory.close()


def test_resumed_context_skips_other_sessions_and_old_calls(tmp_path):
    memory = PersistentMemory(db_path=str(tmp_path / "memory.db"))
    try:
        memory.save_tool_call("session-1", "t1", "calculate", "{}", "4")
        for index in range(12):
            memory.save_tool_call("session-2", "t1", f"tool_{index}", "{}", "result")

        other = _build_startup_memory_context(
            memory, None, exclude_session_id="x", session_id="session-2"
        )
        missing = _build_startup_memory_context(
            memory, None, exclude_session_id="x", session_id="session-3"
        )

        assert "Recent tool calls in this session" in other
        assert "tool_0(" not in other
        assert "tool_11(" in other
        assert "Recent tool calls in this session" not in missing
    finally:
        memory.close()


def test_record_tool_call_stores_json_and_ignores_missing_memory(tmp_path):
    memory = PersistentMemory(db_path=str(tmp_path / "memory.db"))
    try:
        record_tool_call(
            memory=memory,
            session_id="session-1",
            turn_id="turn-1",
            tool_name="calculate",
            arguments={"expression": "2+2"},
            result="4",
        )
        record_tool_call(
            memory=None,
            session_id="session-1",
            turn_id="turn-1",
            tool_name="calculate",
            arguments={},
            result="4",
        )

        rows = memory.get_tool_calls("session-1")

        assert len(rows) == 1
        assert rows[0]["arguments"] == '{"expression": "2+2"}'
    finally:
        memory.close()
