"""Guards for the split of the agent runtime into focused modules."""

import inspect
import pathlib

import pytest

import agent as agent_package
from agent import (
    learning,
    memory_context,
    model_selection,
    provider_selection,
    runtime,
    streaming,
    task_commands,
    task_lease,
    tool_display,
)
from agent.session import session_state

AGENT_DIR = pathlib.Path(inspect.getfile(runtime)).parent


@pytest.mark.parametrize(
    ("function", "module"),
    [
        (tool_display._display_tool_result, tool_display),
        (tool_display._redact_tool_arguments, tool_display),
        (streaming._invoke_with_budget, streaming),
        (streaming._invoke_with_status, streaming),
        (model_selection.inspect_openai_compatible_model_capabilities, model_selection),
        (model_selection.get_robust_chat_model, model_selection),
        (learning._offer_skill_capture, learning),
        (learning._run_learning_suggestion, learning),
        (memory_context._build_startup_memory_context, memory_context),
        (memory_context._run_memory_maintenance, memory_context),
        (task_commands._run_task_management, task_commands),
        (task_lease._maintain_task_lease, task_lease),
    ],
)
def test_extracted_helpers_live_in_their_own_module(function, module):
    assert inspect.getmodule(function) is module


def test_package_facade_still_resolves_every_helper():
    assert agent_package._invoke_with_budget is streaming._invoke_with_budget
    assert agent_package._run_task_management is task_commands._run_task_management
    assert agent_package._run_learning_suggestion is learning._run_learning_suggestion
    assert (
        agent_package._build_startup_memory_context
        is memory_context._build_startup_memory_context
    )
    with pytest.raises(AttributeError):
        _ = agent_package.not_a_real_helper


def test_facade_aliases_are_declared_once():
    from agent import prompts

    source = pathlib.Path(inspect.getfile(agent_package)).read_text()
    for alias in ("_build_bounded_user_input", "trim_history_to_context_budget"):
        assert source.count(f"\n{alias} =") == 1
    assert len(agent_package.__all__) == len(set(agent_package.__all__))
    assert agent_package._build_bounded_user_input is prompts.build_bounded_user_input
    assert (
        agent_package.trim_history_to_context_budget
        is prompts.trim_history_to_context_budget
    )


def test_console_and_session_state_are_shared_singletons():
    assert runtime.console is tool_display.console
    assert runtime.console is streaming.console
    assert runtime.console is task_commands.console
    assert runtime.console is memory_context.console
    assert runtime.console is learning.console
    assert runtime._SESSION_STATS is session_state.SESSION_STATS


def test_task_lease_constants_have_a_single_source():
    assert task_commands.TASK_LEASE_SECONDS == task_lease.TASK_LEASE_SECONDS
    assert task_lease.TASK_LEASE_RENEW_INTERVAL_SECONDS < task_lease.TASK_LEASE_SECONDS


def test_agent_modules_stay_below_the_previous_monolith_size():
    oversized = {
        path.name: len(path.read_text().splitlines())
        for path in AGENT_DIR.glob("*.py")
        if len(path.read_text().splitlines())
        > 4500  # deliberate headroom for Phase 6/G UI and lazy/error handling
    }
    assert oversized == {}


def test_session_startup_and_provider_selection_are_separate_functions():
    import inspect

    from agent.session import session_types

    for helper in (
        runtime._prepare_session,
        runtime._build_session_setup,
        runtime._discard_session_startup,
    ):
        assert inspect.iscoroutinefunction(helper)
        assert inspect.getmodule(helper) is runtime
    assert inspect.iscoroutinefunction(provider_selection._choose_provider)
    assert inspect.getmodule(provider_selection._choose_provider) is provider_selection

    for container in (
        session_types.SessionSetup,
        session_types.ProviderSelection,
        session_types.ProviderPreference,
    ):
        assert inspect.isclass(container)


def test_session_loop_stays_small_after_the_split():
    import inspect

    session_source = inspect.getsource(runtime._run_agent_cli_session)
    # The turn loop body is still large; startup, provider selection,
    # configuration confirmation and the live transcript surface are out.
    # Keep the remaining orchestration under the original 1900-line bound,
    # with a small allowance for the provider-aware thinking-command guard.
    assert len(session_source.splitlines()) < 1920
    assert "_prepare_session(" in session_source
    assert "_choose_provider(" in session_source


def test_session_statistics_reset_only_happens_at_startup():
    """Re-entering the provider menu must not restart the session counters."""
    import inspect

    prepare_source = inspect.getsource(runtime._prepare_session)
    choose_source = inspect.getsource(runtime._choose_provider)
    runtime_source = pathlib.Path(inspect.getfile(runtime)).read_text()

    assert "_SESSION_STATS.reset()" in prepare_source
    assert "_SESSION_STATS.reset()" not in choose_source
    assert "_SESSION_INFO.clear()" not in choose_source
    assert runtime_source.count("_SESSION_STATS.reset()") == 1


def test_startup_owns_its_cleanup_when_setup_fails():
    import inspect

    prepare_source = inspect.getsource(runtime._prepare_session)
    assert "except BaseException:" in prepare_source
    assert "_discard_session_startup()" in prepare_source
    cleanup_source = inspect.getsource(runtime._discard_session_startup)
    assert "memory.close()" in cleanup_source
    assert "heartbeat.cancel()" in cleanup_source
    assert "_TASK_LEASE_HEARTBEAT" in cleanup_source
    assert "if memory is not None:" in cleanup_source


def test_turn_executor_resolves_choose_provider_from_either_patch_target(
    monkeypatch,
):
    from agent import provider_selection, runtime, turn_executor

    original = provider_selection._choose_provider
    runtime_patch = object()
    monkeypatch.setattr(runtime, "_choose_provider", runtime_patch)
    assert turn_executor._resolve_choose_provider() is runtime_patch

    monkeypatch.setattr(runtime, "_choose_provider", original)
    selection_patch = object()
    monkeypatch.setattr(provider_selection, "_choose_provider", selection_patch)
    assert turn_executor._resolve_choose_provider() is selection_patch


def test_command_dispatch_owns_command_entry_points():
    import inspect
    import pathlib

    from agent import command_dispatch, runtime, turn_executor

    for name in (
        "handle_session_command",
        "handle_scroll_command",
        "dispatch_session_command",
        "dispatch_scroll_command",
        "_run_doctor_command",
    ):
        func = getattr(command_dispatch, name)
        assert inspect.getmodule(func) is command_dispatch, name

    runtime_source = pathlib.Path(inspect.getfile(runtime)).read_text()
    for name in ("handle_session_command", "handle_scroll_command"):
        assert f"def {name}" not in runtime_source
    assert "handle_session_command" not in runtime._LAZY_INTERACTIVE_NAMES
    assert "handle_session_command" in runtime._LAZY_COMMAND_DISPATCH_NAMES

    # turn_executor routes dispatch through command_dispatch, not interactive.
    turn_source = pathlib.Path(inspect.getfile(turn_executor)).read_text()
    assert "command_dispatch" in turn_source
    assert "handle_session_command" in turn_source
    assert "handle_scroll_command" in turn_source
