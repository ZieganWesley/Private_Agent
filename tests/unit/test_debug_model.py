"""Unit tests for the debug model that takes replies from the operator."""

import pytest

from agent import model_selection
from agent.providers import debug_model


def test_debug_model_flag_reads_environment(monkeypatch):
    monkeypatch.delenv(debug_model.DEBUG_MODEL_FLAG_ENV, raising=False)
    assert debug_model.debug_model_enabled() is False
    monkeypatch.setenv(debug_model.DEBUG_MODEL_FLAG_ENV, "1")
    assert debug_model.debug_model_enabled() is True
    monkeypatch.setenv(debug_model.DEBUG_MODEL_FLAG_ENV, "no")
    assert debug_model.debug_model_enabled() is False


def test_parse_reply_returns_text_and_turns_escape_into_newline():
    text, tool_calls = debug_model.parse_reply("first line\\nsecond line")

    assert text == "first line\nsecond line"
    assert tool_calls == []


def test_parse_reply_builds_tool_calls_with_json_arguments():
    text, tool_calls = debug_model.parse_reply(
        'TOOL: read_local_file {"path": "README.md"}\nLooking now.'
    )

    assert text == "Looking now."
    assert len(tool_calls) == 1
    assert tool_calls[0]["name"] == "read_local_file"
    assert tool_calls[0]["args"] == {"path": "README.md"}
    assert tool_calls[0]["type"] == "tool_call"


def test_parse_reply_rejects_arguments_that_are_not_a_json_object():
    with pytest.raises(ValueError, match="JSON object") as exc_info:
        debug_model.parse_reply("TOOL: read_local_file [1, 2]")

    assert '{"file_path": "README.md"}' in str(exc_info.value)
    assert '{"path":' not in str(exc_info.value)


def test_parse_reply_rejects_a_tool_line_without_a_name():
    with pytest.raises(ValueError, match="tool name") as exc_info:
        debug_model.parse_reply("TOOL: ")

    assert '{"file_path": "README.md"}' in str(exc_info.value)
    assert '{"path":' not in str(exc_info.value)


@pytest.mark.asyncio
async def test_debug_model_returns_the_typed_reply_and_bound_tools():
    prompts = []
    typed = iter(["?", 'TOOL: calculate {"expression": "2+2"}'])

    def answer(prompt):
        prompts.append(prompt)
        return next(typed)

    model = debug_model.DebugChatModel(input_fn=answer)

    class _Tool:
        name = "calculate"

    assert model.bind_tools([_Tool()]) is model
    response = await model.ainvoke([])

    assert response.content == ""
    assert response.tool_calls[0]["name"] == "calculate"
    assert "Tools: calculate" in prompts[1]


def test_debug_runtime_reports_a_tool_capable_model_without_network(monkeypatch):
    runtime = debug_model.debug_local_runtime()
    monkeypatch.setattr(
        model_selection,
        "detect_openai_compatible_capabilities",
        lambda *_args, **_kwargs: pytest.fail("debug runtime must not probe a network"),
    )

    capabilities = model_selection.inspect_openai_compatible_model_capabilities(
        runtime, debug_model.DEBUG_MODEL_NAME
    )

    assert capabilities["tools"] is True
    assert runtime.models == (debug_model.DEBUG_MODEL_NAME,)
