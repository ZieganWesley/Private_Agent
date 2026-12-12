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
