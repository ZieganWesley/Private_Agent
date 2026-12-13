"""Unit tests for the best-effort agent metrics sink."""

import pytest

from agent import agent_metrics


class _FakeSink:
    def __init__(self):
        self.events = []
        self.closed = False

    def record(self, kind, name, value=1.0, labels=None):
        self.events.append((kind, name, value, labels))

    def close(self):
        self.closed = True


@pytest.fixture
def sink():
    fake = _FakeSink()
    agent_metrics.set_sink(fake)
    try:
        yield fake
    finally:
        agent_metrics.close()


def test_record_forwards_tool_and_turn_events(sink):
    agent_metrics.record("tool", "read_file")
    agent_metrics.record("turn", "completed", 1.5, {"provider": "local"})

    assert sink.events[0] == ("tool", "read_file", 1.0, {})
    assert sink.events[1] == ("turn", "completed", 1.5, {"provider": "local"})


def test_record_ignores_sink_failures():
    class _BrokenSink:
        def record(self, *args, **kwargs):
            raise RuntimeError("database is locked")

        def close(self):
            raise RuntimeError("close failed")

    agent_metrics.set_sink(_BrokenSink())
    try:
        agent_metrics.record("tool", "read_file")
        agent_metrics.record("turn", "completed", 0.2)
    finally:
        agent_metrics.close()

    assert agent_metrics._sink is None


def test_close_releases_the_sink(sink):
    agent_metrics.close()

    assert sink.closed is True
    assert agent_metrics._sink is None


def test_existing_sink_is_reused(sink):
    assert agent_metrics._get_sink() is sink
    agent_metrics.record("tool", "read_file")

    assert len(sink.events) == 1


@pytest.mark.asyncio
async def test_turn_loop_records_tool_round_and_turn_metrics(tmp_path, monkeypatch):
    """One scripted tool round must leave tool, round and turn rows on disk."""
    from types import SimpleNamespace

    import agent.runtime as runtime
    from agent.session import session_turn_loop
    from repository_intelligence.metrics import AgentMetrics

    db_path = str(tmp_path / "metrics.db")
    agent_metrics.set_sink(AgentMetrics(db_path=db_path))
    try:

        class _State:
            tool_tasks = []
            blocked_tool_messages = []
            declined_media_calls = []
            authorized_planning_searches = {}
            tool_call_count = 0

        async def _noop(*_args, **_kwargs):
            return None

        class _UI:
            def print_markup(self, *_args):
                return None

        monkeypatch.setattr(runtime, "_PreflightState", lambda **_kwargs: _State())
        monkeypatch.setattr(runtime, "_preflight_tool_calls", _noop)
        monkeypatch.setattr(runtime, "_display_tool_request", lambda *_a: None)
        monkeypatch.setattr(runtime, "compact_loop_messages", _noop)
        monkeypatch.setattr(runtime, "messages_tokens", lambda *_a, **_k: 1)
        monkeypatch.setattr(runtime, "message_text", lambda msg: msg.content or "")
        monkeypatch.setattr(
            runtime.f_integration, "record_iteration", lambda *_a, **_k: 0.0
        )
        monkeypatch.setattr(
            runtime.f_integration, "finish_iteration", lambda *_a, **_k: None
        )
        monkeypatch.setattr(
            runtime.f_integration, "get_plan_summary", lambda *_a, **_k: ""
        )
        monkeypatch.setattr(
            runtime.f_integration, "is_synthetic_plan", lambda *_a, **_k: True
        )

        async def _execute_tool_batch(**_kwargs):
            return SimpleNamespace(content="answer", tool_calls=None), False

        async def _invoke_with_status(*_args, **_kwargs):
            return SimpleNamespace(content="answer", tool_calls=None)

        monkeypatch.setattr(runtime, "_execute_tool_batch", _execute_tool_batch)
        monkeypatch.setattr(runtime, "_invoke_with_status", _invoke_with_status)

        response = SimpleNamespace(
            content="",
            tool_calls=[{"id": "call-1", "name": "read_file", "args": {}}],
        )
        final, _tools, _bound = await session_turn_loop.run_agent_turn(
            response,
            session_ui=_UI(),
            f_state={},
            turn_control=SimpleNamespace(
                stop_requested=False, drain=lambda: [], cancel_event=None
            ),
            steering_channel=None,
            messages=[],
            tool_iteration_limit=2,
            tool_call_limit=4,
            turn_limits=SimpleNamespace(stop_message=lambda: "stop"),
            planning_only=False,
            turn_permission_mode="auto",
            provider_type="local",
            capabilities={},
            start_time=0.0,
            deadline=1e9,
            memory=object(),
            network_consent_state=None,
            planning_research_citations=[],
            session_id="s1",
            base_tools_list=[],
            user_input="hi",
            llm=object(),
            llm_with_tools=object(),
            tools_list=[],
            context_stats={"max": 100},
            selected_model="m",
            thinking_enabled=False,
        )
        agent_metrics.record("turn", "completed", 0.5, {"provider": "local"})
    finally:
        agent_metrics.close()

    assert final.content == "answer"
    report = AgentMetrics(db_path=db_path)
    try:
        text = report.health_report()
    finally:
        report.close()
    assert "tool/read_file: count=1" in text
    assert "round/completed: count=1" in text
    assert "turn/completed: count=1" in text
