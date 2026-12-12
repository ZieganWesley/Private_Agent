"""Scripted agent behaviour cases.

These cases check agent decisions, not model prose: mission guards, evidence
checks, tool limits and metrics recording. They run offline.
"""

import json

import pytest

from agent import agent_metrics, task_orchestrator
from agent.missions import MissionController
from config import defaults
from database import PersistentMemory


@pytest.fixture
def memory():
    store = PersistentMemory(":memory:")
    try:
        yield store
    finally:
        store.close()


def _mission(memory, **kwargs):
    return MissionController.start(
        memory,
        "session-eval",
        "harden the agent",
        [
            {"step_id": "s1", "description": "record metrics"},
            {"step_id": "s2", "description": "bound tool rounds"},
        ],
        **kwargs,
    )


def test_repeated_identical_tool_calls_trip_the_no_progress_guard(memory):
    controller = _mission(memory)
    assert controller.begin_iteration()

    assert controller.record_tool_call("read_file", {"path": "a"}, success=True)
    assert controller.record_tool_call("read_file", {"path": "a"}, success=True)
    allowed = controller.record_tool_call("read_file", {"path": "a"}, success=True)

    assert allowed is False
    assert controller.status == "failed"
    assert "No progress" in controller.mission()["last_error"]


def test_consecutive_tool_failures_stop_the_mission(memory):
    controller = _mission(memory)
    assert controller.begin_iteration()

    for index in range(3):
        allowed = controller.record_tool_call(
            "run_shell", {"index": index}, success=False, error="exit 1"
        )

    assert allowed is False
    assert controller.status == "failed"


def test_iteration_budget_stops_the_loop(memory):
    controller = _mission(memory, max_iterations=1)
    assert controller.begin_iteration()

    assert controller.begin_iteration() is False
    assert controller.status == "failed"


def test_a_step_needs_verified_evidence(memory):
    controller = _mission(memory)
    controller.begin_iteration()
    controller.next_step()

    with pytest.raises(ValueError, match="not verified"):
        controller.complete_step(
            "s1", {"type": "test", "ref": "pytest -q", "result": "1"}
        )

    controller.complete_step("s1", {"type": "test", "ref": "pytest -q", "result": "0"})
    stored = controller.mission()["plan"]["steps"][0]["evidence"]
    assert json.loads(stored)["ref"] == "pytest -q"


def test_agent_metrics_records_tool_and_turn_events():
    class _Sink:
        def __init__(self):
            self.events = []

        def record(self, kind, name, value=1.0, labels=None):
            self.events.append((kind, name))

        def close(self):
            pass

    sink = _Sink()
    agent_metrics.set_sink(sink)
    try:
        agent_metrics.record("tool", "read_file")
        agent_metrics.record("turn", "completed", 0.5)
    finally:
        agent_metrics.close()

    assert ("tool", "read_file") in sink.events
    assert ("turn", "completed") in sink.events


def test_tool_limits_are_positive_and_bounded():
    agent_defaults = defaults.DEFAULT_CONFIG["agent"]

    assert 0 < agent_defaults["max_tool_iterations"] <= 200
    assert 0 < agent_defaults["max_tool_calls"] <= 1000


def test_legacy_text_evidence_still_loads():
    record = task_orchestrator.normalize_evidence("done by hand")

    assert record is not None
    assert record.type == "manual"
    assert task_orchestrator.verify_step("done by hand")
