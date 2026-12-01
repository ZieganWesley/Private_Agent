"""Tests for provider-aware thinking command availability."""

from agent import runtime


def test_thinking_commands_disabled_for_incapable_provider():
    assert runtime._thinking_commands_disabled_for({"thinking": False}) is True
    assert runtime._thinking_commands_disabled_for({}) is True
    assert runtime._thinking_commands_disabled_for(None) is True


def test_thinking_commands_enabled_for_capable_provider(monkeypatch):
    monkeypatch.setattr(runtime, "THINKING_OVERRIDE", False)
    assert runtime._thinking_commands_disabled_for({"thinking": True}) is False


def test_thinking_override_enables_disabled_commands(monkeypatch):
    monkeypatch.setattr(runtime, "THINKING_OVERRIDE", True)
    assert runtime._thinking_commands_disabled_for({"thinking": False}) is False
    monkeypatch.setattr(runtime, "THINKING_OVERRIDE", False)


def test_invocation_guard_blocks_disabled_thinking_command_for_incapable_provider(
    monkeypatch,
):
    monkeypatch.setattr(runtime, "THINKING_OVERRIDE", False)
    assert (
        runtime._is_thinking_command_blocked("/thinking on", {"thinking": False})
        is True
    )
    assert runtime._is_thinking_command_blocked("/effort high", {}) is True


def test_invocation_guard_allows_thinking_command_for_capable_provider(monkeypatch):
    monkeypatch.setattr(runtime, "THINKING_OVERRIDE", False)
    assert (
        runtime._is_thinking_command_blocked("/thinking on", {"thinking": True})
        is False
    )


def test_invocation_guard_ignores_non_thinking_commands(monkeypatch):
    monkeypatch.setattr(runtime, "THINKING_OVERRIDE", False)
    assert runtime._is_thinking_command_blocked("/help", {"thinking": False}) is False
