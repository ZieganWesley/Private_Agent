import asyncio
import threading
from types import SimpleNamespace

import pytest

from agent.permissions import (
    evaluate_permission_rules,
    permission_rule_matches,
)


def test_permission_rule_matches_tool_name_only():
    assert permission_rule_matches("edit_local_file", "edit_local_file", {}) is True
    assert permission_rule_matches("run_shell_command", "edit_local_file", {}) is False


def test_permission_rule_matches_arg_pattern():
    assert permission_rule_matches(
        "run_shell_command(npm test)", "run_shell_command", {"command": "npm test"}
    )
    assert not permission_rule_matches(
        "run_shell_command(npm test)", "run_shell_command", {"command": "rm -rf /"}
    )


def test_permission_rule_wildcard_arg_pattern():
    assert permission_rule_matches(
        "edit_local_file(src/*.py)", "edit_local_file", {"file_path": "src/main.py"}
    )
    assert not permission_rule_matches(
        "edit_local_file(src/*.py)", "edit_local_file", {"file_path": "docs/readme.md"}
    )


def test_permission_rule_empty_or_missing_pattern_matches_all():
    assert permission_rule_matches(
        "read_local_file()", "read_local_file", {"path": "x"}
    )
    assert permission_rule_matches(
        "read_local_file(  )", "read_local_file", {"path": "x"}
    )


def test_permission_rule_malformed_returns_false():
    assert not permission_rule_matches("not a rule", "read_local_file", {})
    assert not permission_rule_matches("", "read_local_file", {})


def test_evaluate_permission_rules_deny_precedence():
    decision, rule = evaluate_permission_rules(
        allow_rules=["run_shell_command(*)"],
        deny_rules=["run_shell_command(rm *)"],
        name="run_shell_command",
        args={"command": "rm -rf /tmp"},
    )
    assert decision == "deny"
    assert rule == "run_shell_command(rm *)"


def test_evaluate_permission_rules_allow_when_no_deny():
    decision, rule = evaluate_permission_rules(
        allow_rules=["edit_local_file(src/*.py)"],
        deny_rules=[],
        name="edit_local_file",
        args={"file_path": "src/main.py"},
    )
    assert decision == "allow"
    assert rule == "edit_local_file(src/*.py)"


def test_evaluate_permission_rules_none_when_no_match():
    decision, rule = evaluate_permission_rules(
        allow_rules=["edit_local_file(src/*.py)"],
        deny_rules=["run_shell_command(rm *)"],
        name="read_local_file",
        args={"path": "README.md"},
    )
    assert decision is None
    assert rule is None


def test_evaluate_permission_rules_handles_none_inputs():
    decision, rule = evaluate_permission_rules(None, None, "read_local_file", {})
    assert decision is None
    assert rule is None


def _console(answer: str = "yes", printed: list | None = None):
    from types import SimpleNamespace

    printed = printed if printed is not None else []
    return SimpleNamespace(
        input=lambda *a, **k: answer,
        print=lambda message="", *a, **k: printed.append(str(message)),
    )


@pytest.mark.asyncio
async def test_full_mode_requires_a_typed_confirmation():
    from agent.permissions import enforce_full_mode_confirmation

    assert (
        await enforce_full_mode_confirmation("full", _console("yes"), lambda: True)
        == "full"
    )
    # A single keypress is not the deliberate confirmation full mode needs.
    assert (
        await enforce_full_mode_confirmation("full", _console("y"), lambda: True)
        == "auto"
    )
    assert (
        await enforce_full_mode_confirmation("full", _console(""), lambda: True)
        == "auto"
    )


@pytest.mark.asyncio
async def test_full_mode_confirmation_is_refused_without_a_terminal():
    from agent.permissions import enforce_full_mode_confirmation

    printed: list = []
    console = _console("yes", printed)

    assert (
        await enforce_full_mode_confirmation("full", console, lambda: False) == "auto"
    )
    assert any("interactive confirmation" in message for message in printed)


@pytest.mark.asyncio
async def test_full_mode_confirmation_warning_names_what_it_grants():
    from agent.permissions import enforce_full_mode_confirmation

    printed: list = []
    await enforce_full_mode_confirmation("full", _console("no", printed), lambda: True)

    warning = " ".join(printed)
    assert "shell commands" in warning
    assert "without another prompt" in warning


@pytest.mark.asyncio
async def test_non_full_modes_are_returned_without_asking():
    from agent.permissions import enforce_full_mode_confirmation

    prompts: list = []

    def fail_if_asked(*_args, **_kwargs):
        prompts.append("asked")
        raise AssertionError("non-full modes must not prompt")

    console = SimpleNamespace(input=fail_if_asked, print=lambda *a, **k: None)
    for mode in ("auto", "manual", "monitored"):
        assert await enforce_full_mode_confirmation(mode, console, lambda: True) == mode
    assert prompts == []


@pytest.mark.asyncio
async def test_tool_approval_keeps_its_y_n_prompt():
    """The async seam keeps the documented y/N/a/p choices and registers ``a``."""
    from agent.permissions import prompt_tool_approval

    prompts: list[str] = []
    allowed: list[str] = []
    console = SimpleNamespace(
        input=lambda prompt: (prompts.append(prompt), "a")[1],
        print=lambda *a, **k: None,
    )

    approved = await prompt_tool_approval(
        console=console,
        name="edit_local_file",
        description="edit a note",
        safe_args={"file_path": "notes.txt"},
        on_always_allow_session=allowed.append,
    )

    assert approved is True
    assert allowed == ["edit_local_file"]
    assert prompts and "Approve tool 'edit_local_file'" in prompts[0]
    assert "Run? [y/N/a (session)/p (project)]" in prompts[0]


@pytest.mark.asyncio
async def test_tool_approval_prompt_does_not_block_the_event_loop():
    """A pending approval must leave the event loop free to keep working.

    The read blocks on a worker thread; a heartbeat coroutine on the loop can
    only release it if the loop never waited on the prompt itself.
    """
    from agent.permissions import prompt_tool_approval

    answered = threading.Event()

    def blocking_input(prompt: str) -> str:
        # Stand in for a user reading the prompt.
        assert answered.wait(timeout=5), "the approval prompt blocked the event loop"
        return "y"

    console = SimpleNamespace(input=blocking_input, print=lambda *a, **k: None)

    async def heartbeat() -> None:
        await asyncio.sleep(0.05)
        answered.set()

    approved, _ = await asyncio.gather(
        prompt_tool_approval(
            console=console,
            name="edit_local_file",
            description="",
            safe_args={"file_path": "notes.txt"},
        ),
        heartbeat(),
    )

    assert approved is True
