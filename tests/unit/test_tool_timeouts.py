import pytest

from tools.tool_timeouts import (
    DEFAULT_TOOL_TIMEOUT,
    MAX_TOOL_TIMEOUT,
    MIN_TOOL_TIMEOUT,
    TOOL_TIMEOUTS,
    get_tool_timeout,
    run_with_tool_timeout,
)


def test_default_for_unknown_tool():
    assert get_tool_timeout("no_such_tool") == DEFAULT_TOOL_TIMEOUT


def test_table_value_for_known_tool():
    assert get_tool_timeout("run_shell_command") == TOOL_TIMEOUTS["run_shell_command"]


def test_none_and_empty_use_default():
    assert get_tool_timeout(None) == DEFAULT_TOOL_TIMEOUT
    assert get_tool_timeout("") == DEFAULT_TOOL_TIMEOUT


def test_overrides_take_precedence():
    assert (
        get_tool_timeout("run_shell_command", overrides={"run_shell_command": 5}) == 5
    )


def test_override_invalid_falls_back():
    assert (
        get_tool_timeout("run_shell_command", overrides={"run_shell_command": 0})
        == TOOL_TIMEOUTS["run_shell_command"]
    )
    assert (
        get_tool_timeout("run_shell_command", overrides={"run_shell_command": "nope"})
        == TOOL_TIMEOUTS["run_shell_command"]
    )


def test_env_override(monkeypatch):
    monkeypatch.setenv("PRIVATE_AGENT_TOOL_TIMEOUT_WEB_SEARCH", "10")
    assert get_tool_timeout("web_search") == 10


def test_env_invalid_falls_back(monkeypatch):
    monkeypatch.setenv("PRIVATE_AGENT_TOOL_TIMEOUT_WEB_SEARCH", "bogus")
    assert get_tool_timeout("web_search") == TOOL_TIMEOUTS["web_search"]


def test_bounds_clamp(monkeypatch):
    monkeypatch.setenv("PRIVATE_AGENT_TOOL_TIMEOUT_WEB_SEARCH", "100000")
    assert get_tool_timeout("web_search") == MAX_TOOL_TIMEOUT
    monkeypatch.setenv("PRIVATE_AGENT_TOOL_TIMEOUT_WEB_SEARCH", "0.001")
    assert get_tool_timeout("web_search") == MIN_TOOL_TIMEOUT


def test_custom_default():
    assert get_tool_timeout("no_such_tool", default=7) == 7


@pytest.mark.asyncio
async def test_run_with_tool_timeout_times_out():
    async def slow():
        import asyncio

        await asyncio.sleep(10)
        return "done"

    with pytest.raises(TimeoutError):
        await run_with_tool_timeout("no_such_tool", slow(), default=0.05)


@pytest.mark.asyncio
async def test_run_with_tool_timeout_returns_result():
    async def fast():
        return 42

    assert await run_with_tool_timeout("no_such_tool", fast(), default=5) == 42


def test_table_keys_are_strings_with_positive_values():
    for name, value in TOOL_TIMEOUTS.items():
        assert isinstance(name, str) and name
        assert isinstance(value, (int, float)) and value > 0
