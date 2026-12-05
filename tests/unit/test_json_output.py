import io
import json

import pytest

from ui import json_output


def test_emit_event_dict(monkeypatch):
    buf = io.StringIO()
    monkeypatch.setattr("sys.stdout", buf)
    json_output.emit_event({"a": 1})
    line = buf.getvalue().strip()
    payload = json.loads(line)
    # A reader of the old, unversioned keys needs no change.
    assert payload["a"] == 1
    assert payload["schema_version"] == json_output.JSON_SCHEMA_VERSION


def test_emit_event_dataclass(monkeypatch):
    from dataclasses import dataclass

    @dataclass
    class E:
        x: int = 5

    buf = io.StringIO()
    monkeypatch.setattr("sys.stdout", buf)
    json_output.emit_event(E())
    line = buf.getvalue().strip()
    payload = json.loads(line)
    assert payload["x"] == 5
    assert payload["schema_version"] == json_output.JSON_SCHEMA_VERSION


def test_every_emitted_line_carries_the_schema_version(monkeypatch):
    """A headless reader can refuse a stream it does not understand."""
    buf = io.StringIO()
    monkeypatch.setattr("sys.stdout", buf)
    for event in ({"event": "turn_started", "turn_id": "t1"}, object()):
        json_output.emit_event(event)

    lines = [json.loads(line) for line in buf.getvalue().splitlines()]
    assert [line["schema_version"] for line in lines] == [1, 1]
    assert lines[0]["event"] == "turn_started"
    assert lines[1]["value"]


def test_event_line_is_versioned_and_keeps_the_payload(monkeypatch):
    """The response line uses the same versioned writer as the event lines."""
    line = json_output.event_line({"response": "hello"})
    assert line.endswith("\n")
    payload = json.loads(line)
    assert payload == {"response": "hello", "schema_version": 1}


@pytest.mark.parametrize("version", [0, 2, 99, "1", None])
def test_payload_cannot_override_the_schema_version(monkeypatch, version):
    """The writer owns the version; an event payload cannot relabel the stream."""
    buf = io.StringIO()
    monkeypatch.setattr("sys.stdout", buf)
    json_output.emit_event({"schema_version": version, "a": 1})

    payload = json.loads(buf.getvalue().strip())
    assert payload["schema_version"] == json_output.JSON_SCHEMA_VERSION
    assert payload["a"] == 1
