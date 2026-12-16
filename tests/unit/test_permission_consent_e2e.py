"""End-to-end permission and consent checks for issue #119 tool classes."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from agent import execute_tool_call
from agent.permissions import (
    MONITORED_COMMAND_TOOL_NAMES,
    MUTATING_TOOL_NAMES,
)
from sandbox import SandboxManager
from tools import (
    NETWORK_TOOL_NAMES,
    ToolContext,
    get_tool_context,
    set_tool_context,
)

_CLASS_TOOLS = {
    "write": "edit_local_file",
    "shell": "run_shell_command",
    "web": "download_web_file",
    "todo": "delete_personal_todo",
    "background": "start_background_process",
}


def _fake_tool(name: str):
    tool = MagicMock()
    tool.name = name
    tool.description = f"fake {name}"
    tool.ainvoke = AsyncMock(return_value=f"{name} ran")
    return tool


@pytest.fixture
def runtime_tools(monkeypatch, tmp_path):
    import agent.runtime as runtime

    SandboxManager.set_root(str(tmp_path))
    set_tool_context(ToolContext(db_path=str(tmp_path / "memory.db")))
    tools = {}
    for name in _CLASS_TOOLS.values():
        tool = _fake_tool(name)
        tools[name] = tool
        monkeypatch.setitem(runtime.AVAILABLE_TOOLS, name, tool)
    monkeypatch.setattr(runtime.sys, "stdin", MagicMock(isatty=lambda: True))
    monkeypatch.setattr(runtime.get_tool_context(), "interactive", True)
    monkeypatch.setattr(runtime, "_ALWAYS_ALLOWED_TOOLS", set())
    monkeypatch.setattr(runtime, "PERMISSION_DENY_RULES", [])
    monkeypatch.setattr(runtime, "PERMISSION_ALLOW_RULES", [])
    return runtime, tools


@pytest.mark.asyncio
@pytest.mark.parametrize("category", sorted(_CLASS_TOOLS))
async def test_mutating_tool_classes_need_approval_in_auto_mode(
    runtime_tools, category
):
    runtime, tools = runtime_tools
    name = _CLASS_TOOLS[category]
    assert name in MUTATING_TOOL_NAMES
    prompts = []
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(
        runtime.console,
        "input",
        lambda prompt: prompts.append(str(prompt)) or "n",
    )
    try:
        result = await execute_tool_call(
            {"name": name, "args": {"command": "echo hi"}, "id": f"deny-{name}"},
            permission_mode="auto",
            network_authorized=category == "web",
        )
    finally:
        monkeypatch.undo()
    assert "declined" in result.content
    tools[name].ainvoke.assert_not_awaited()
    assert prompts


@pytest.mark.asyncio
@pytest.mark.parametrize("category", sorted(_CLASS_TOOLS))
async def test_approved_mutating_tool_classes_run(runtime_tools, category):
    runtime, tools = runtime_tools
    name = _CLASS_TOOLS[category]
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(runtime.console, "input", lambda _prompt: "y")
    try:
        result = await execute_tool_call(
            {"name": name, "args": {"command": "echo hi"}, "id": f"allow-{name}"},
            permission_mode="auto",
            network_authorized=category == "web",
        )
    finally:
        monkeypatch.undo()
    assert result.content == f"{name} ran"
    tools[name].ainvoke.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("category", sorted(_CLASS_TOOLS))
async def test_noninteractive_mutating_tool_classes_are_refused(
    runtime_tools, category
):
    runtime, tools = runtime_tools
    name = _CLASS_TOOLS[category]
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(runtime.sys, "stdin", MagicMock(isatty=lambda: False))
    try:
        result = await execute_tool_call(
            {"name": name, "args": {}, "id": f"no-tty-{name}"},
            permission_mode="auto",
            network_authorized=category == "web",
        )
    finally:
        monkeypatch.undo()
    assert "requires interactive approval" in result.content
    tools[name].ainvoke.assert_not_awaited()


@pytest.mark.asyncio
async def test_web_tool_without_network_consent_makes_no_request(runtime_tools):
    runtime, tools = runtime_tools
    name = _CLASS_TOOLS["web"]
    assert name in NETWORK_TOOL_NAMES
    result = await execute_tool_call(
        {"name": name, "args": {"url": "https://example.com"}, "id": "no-consent"},
        permission_mode="full",
        network_authorized=False,
    )
    assert "not authorized" in result.content
    tools[name].ainvoke.assert_not_awaited()


@pytest.mark.asyncio
async def test_monitored_mode_asks_only_for_monitored_command_tools(runtime_tools):
    runtime, tools = runtime_tools
    write = _CLASS_TOOLS["write"]
    shell = _CLASS_TOOLS["shell"]
    assert shell in MONITORED_COMMAND_TOOL_NAMES
    assert write not in MONITORED_COMMAND_TOOL_NAMES
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(runtime.console, "input", lambda _prompt: "n")
    try:
        write_result = await execute_tool_call(
            {"name": write, "args": {}, "id": "mon-write"},
            permission_mode="monitored",
        )
        shell_result = await execute_tool_call(
            {"name": shell, "args": {"command": "echo hi"}, "id": "mon-shell"},
            permission_mode="monitored",
        )
    finally:
        monkeypatch.undo()
    assert write_result.content == f"{write} ran"
    assert "declined" in shell_result.content
    tools[write].ainvoke.assert_awaited_once()
    tools[shell].ainvoke.assert_not_awaited()


@pytest.mark.asyncio
async def test_permission_deny_rule_stops_tool_before_approval(runtime_tools):
    runtime, tools = runtime_tools
    name = _CLASS_TOOLS["write"]
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(runtime, "PERMISSION_DENY_RULES", [f"{name}(*)"])
    try:
        result = await execute_tool_call(
            {"name": name, "args": {"file_path": "a.txt"}, "id": "rule-deny"},
            permission_mode="full",
        )
    finally:
        monkeypatch.undo()
    assert "denied by permission rule" in result.content
    tools[name].ainvoke.assert_not_awaited()


@pytest.mark.asyncio
async def test_tool_context_interactive_flag_is_used(runtime_tools):
    runtime, tools = runtime_tools
    name = _CLASS_TOOLS["todo"]
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(get_tool_context(), "interactive", False)
    try:
        result = await execute_tool_call(
            {"name": name, "args": {"todo_id": 1}, "id": "noninteractive-context"},
            permission_mode="auto",
        )
    finally:
        monkeypatch.undo()
    assert "requires interactive approval" in result.content
    tools[name].ainvoke.assert_not_awaited()
