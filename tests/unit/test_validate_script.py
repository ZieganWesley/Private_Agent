"""Focused checks for the local CI validation helper."""

from __future__ import annotations

import json

from scripts import validate


def _good_streams():
    stdout = "\n".join(
        [
            json.dumps({"event": "session_start", "schema_version": 1}),
            json.dumps({"response": validate.HEADLESS_REPLY, "schema_version": 1}),
        ]
    )
    prompts = json.dumps({"call": 1, "messages": [{"role": "human", "content": "hi"}]})
    return stdout, prompts


def test_headless_output_validation_accepts_versioned_json_only():
    stdout, prompts = _good_streams()

    assert validate.validate_headless_output(stdout, prompts) == []


def test_headless_output_validation_flags_human_lines():
    stdout, prompts = _good_streams()

    problems = validate.validate_headless_output(
        "human startup line\n" + stdout, prompts
    )

    assert any("not JSON" in problem for problem in problems)


def test_headless_output_validation_flags_missing_response_and_prompt():
    stdout = json.dumps({"event": "session_start", "schema_version": 1})

    problems = validate.validate_headless_output(stdout, "")

    assert any("no response line" in problem for problem in problems)
    assert any("prompt dump is empty" in problem for problem in problems)


def test_build_steps_respects_skip_flags():
    names = [step.name for step in validate.build_steps(static=False, tests=False)]

    assert names == ["CLI smoke", "performance gate"]
