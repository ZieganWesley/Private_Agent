"""Configuration shell: banners, picker, session table and completion gate."""

from __future__ import annotations

import io

import pytest
from rich.console import Console

from agent.deferred_model import DeferredModel, resolve_selection_models
from database import PersistentMemory
from ui.config_flow import (
    ConfigStep,
    ConfigurationController,
    build_configuration_summary,
    config_progress_banner,
    confirm_enter_chat,
)
from ui.directory_picker import (
    inspect_folder,
    permission_badge_table,
    pick_directory,
    picker_entries,
)
from ui.session_picker import (
    recent_sessions,
    recent_sessions_table,
    select_recent_session,
)


def _console() -> tuple[Console, io.StringIO]:
    stream = io.StringIO()
    return Console(file=stream, width=200, no_color=True), stream


def _render(renderable) -> str:
    console, stream = _console()
    console.print(renderable)
    return stream.getvalue()


class _RecordingConsole:
    is_terminal = True

    def __init__(self) -> None:
        self.cleared = 0
        self.printed: list[object] = []

    def clear(self) -> None:
        self.cleared += 1

    def print(self, value: object) -> None:
        self.printed.append(value)


def test_progress_banner_marks_completed_active_and_upcoming_steps():
    rendered = _render(
        config_progress_banner(
            ConfigStep.RAG_RUNTIME,
            completed={ConfigStep.WORKSPACE},
            detail="Select documents.",
        )
    )

    assert "✓ 1. Workspace" in rendered
    assert "▸ 2. RAG & Runtime" in rendered
    assert "3. Session & Permissions" in rendered
    assert "4. Provider & Model" in rendered
    assert "Select documents." in rendered


def test_controller_only_isolates_screens_when_enabled():
    console = _RecordingConsole()
    enabled = ConfigurationController(console, enabled=True)
    enabled.enter_step(ConfigStep.WORKSPACE)
    enabled.complete_step(ConfigStep.WORKSPACE)
    enabled.enter_step(ConfigStep.RAG_RUNTIME)
    enabled.finish()

    assert console.cleared == 3
    assert len(console.printed) == 2
    assert enabled.completed == {ConfigStep.WORKSPACE}

    disabled_console = _RecordingConsole()
    disabled = ConfigurationController(disabled_console, enabled=False)
    disabled.enter_step(ConfigStep.WORKSPACE)
    assert disabled_console.cleared == 0
    assert disabled_console.printed == []


def test_deferred_model_does_not_construct_before_confirmation():
    constructed: list[object] = []

    def factory():
        model = object()
        constructed.append(model)
        return model

    deferred = DeferredModel(factory)

    assert deferred.resolved is False
    assert constructed == []
    assert deferred.resolve() is constructed[0]
    assert deferred.resolve() is constructed[0]
    assert len(constructed) == 1


def test_deferred_tool_binding_stays_lazy_until_resolved():
    constructed: list[object] = []

    class Model:
        def bind_tools(self, tools):
            return (self, tools)

    deferred = DeferredModel(lambda: constructed.append(Model()) or constructed[-1])
    bound = deferred.bind_tools(["tool"])

    assert constructed == []
    assert bound.resolve() == (constructed[0], ["tool"])


def test_resolve_selection_models_returns_resolved_clients():
    from types import SimpleNamespace

    class Model:
        def bind_tools(self, tools):
            return (self, tools)

    deferred = DeferredModel(Model)
    selection = SimpleNamespace(llm=deferred, llm_with_tools=deferred.bind_tools([]))

    resolved = resolve_selection_models(selection)

    assert not isinstance(resolved.llm, DeferredModel)
    assert not isinstance(resolved.llm_with_tools, DeferredModel)


def test_configuration_summary_and_gate_return_enter_or_reconfigure():
    console, stream = _console()
    summary = build_configuration_summary(
        provider="Local (llama.cpp)",
        model="local-model",
        permission="auto",
        workspace="/work/project",
        rag_path="/work/rag",
        rag_active=True,
        session_id="session_example",
    )
    answers = iter(["invalid", "r"])
    assert (
        confirm_enter_chat(console, summary, input_fn=lambda _prompt: next(answers))
        == "reconfigure"
    )
    assert "Configuration Complete" in stream.getvalue()
    assert "invalid" not in stream.getvalue()

    assert confirm_enter_chat(console, summary, input_fn=lambda _prompt: "y") == "enter"


def test_permission_report_and_table_show_rwx_and_posix_mode(tmp_path):
    report = inspect_folder(tmp_path)

    assert report.exists and report.is_dir
    assert report.accessible
    assert report.badge == "rwx"
    rendered = _render(permission_badge_table(report, label="Workspace"))
    assert "Workspace Permissions" in rendered
    assert "EXISTS" in rendered
    assert "READ (r)" in rendered
    assert "WRITE (w)" in rendered
    assert "EXEC (x)" in rendered
    assert report.mode_octal in rendered


def test_directory_picker_navigates_into_a_child_and_chooses_it(tmp_path):
    child = tmp_path / "alpha"
    child.mkdir()
    (tmp_path / "beta").mkdir()
    console, stream = _console()
    answers = iter(["2", "c"])

    chosen = pick_directory(
        console,
        "Workspace",
        tmp_path,
        input_fn=lambda _prompt: next(answers),
    )

    assert chosen == child
    entries = picker_entries(tmp_path)
    assert entries[0].parent
    assert entries[1].label == "alpha/"
    assert "alpha/" in stream.getvalue()


def test_directory_picker_types_and_creates_a_missing_directory(tmp_path):
    target = tmp_path / "created" / "nested"
    console, _stream = _console()
    answers = iter(["t", str(target), "y"])

    chosen = pick_directory(
        console,
        "RAG documents",
        tmp_path,
        input_fn=lambda _prompt: next(answers),
    )

    assert chosen == target
    assert target.is_dir()


def test_directory_picker_can_skip_optional_rag_folder(tmp_path):
    console, _stream = _console()

    assert (
        pick_directory(
            console,
            "RAG documents",
            tmp_path,
            input_fn=lambda _prompt: "s",
            allow_skip=True,
        )
        is None
    )


def test_recent_sessions_table_uses_real_metadata_and_focus(tmp_path):
    memory = PersistentMemory(str(tmp_path / "memory.sqlite"))
    memory.save_message("session_old", "human", "An older request")
    memory.save_message("session_new", "human", "Investigate the parser")
    memory.save_message("session_new", "ai", "I will inspect it")

    sessions = recent_sessions(memory)
    rendered = _render(recent_sessions_table(sessions))

    assert [item.session_id for item in sessions] == ["session_new", "session_old"]
    assert sessions[0].messages == 2
    assert "Investigate the parser" in rendered
    assert "Recent Sessions" in rendered
    assert "session_new" in rendered
    memory.close()


def test_select_recent_session_accepts_latest_number_or_new(tmp_path):
    memory = PersistentMemory(str(tmp_path / "memory.sqlite"))
    memory.save_message("session_old", "human", "Older")
    memory.save_message("session_new", "human", "Newer")
    sessions = recent_sessions(memory)
    console, _stream = _console()

    assert (
        select_recent_session(console, sessions, input_fn=lambda _prompt: "1")
        == "session_new"
    )
    assert (
        select_recent_session(console, sessions, input_fn=lambda _prompt: "2")
        == "session_old"
    )
    assert (
        select_recent_session(console, sessions, input_fn=lambda _prompt: "n") is None
    )
    memory.close()


def test_directory_paths_are_not_treated_as_markup(tmp_path):
    report = inspect_folder(tmp_path / "missing")
    rendered = _render(permission_badge_table(report, label="[bold]Workspace[/bold]"))
    assert "[bold]Workspace[/bold] Permissions" in rendered
    assert str(report.path) in rendered
    assert not report.accessible


def test_configuration_screen_finishes_only_after_confirmation_work(monkeypatch):
    """The last stage's logs stay on its page until the chat is ready."""
    import ui.config_flow as config_flow

    class Controller:
        enabled = True

        def __init__(self) -> None:
            self.calls: list[str] = []
            self.completed: set = set()
            self.current = None

        def complete(self) -> None:
            self.calls.append("complete")

        def finish(self) -> None:
            self.calls.append("finish")

    controller = Controller()
    monkeypatch.setattr(
        config_flow, "confirm_enter_chat", lambda *_args, **_kwargs: "enter"
    )
    console, _stream = _console()

    action = config_flow.run_configuration_gate(
        console,
        controller,
        provider="Local (llama.cpp)",
        model="local-model",
        permission="auto",
        workspace="/work/project",
        rag_path="/work/rag",
        rag_active=False,
        rag_pending=True,
        session_id="session_example",
    )

    assert action == "enter"
    assert controller.calls == ["complete"]

    config_flow.finish_configuration_screen(controller)

    assert controller.calls == ["complete", "finish"]


def test_configuration_summary_reports_pending_rag_indexing():
    rendered = _render(
        build_configuration_summary(
            provider="Local (llama.cpp)",
            model="local-model",
            permission="auto",
            workspace="/work/project",
            rag_path="/work/rag",
            rag_active=False,
            rag_pending=True,
            session_id="session_example",
        )
    )

    assert "pending confirmation" in rendered


def test_session_setup_defers_rag_indexing_until_confirmation():
    import inspect

    import agent.runtime as runtime
    from agent.session import session_orchestration

    setup_source = inspect.getsource(runtime._build_session_setup)
    assert "initialize_rag_session" not in setup_source
    assert "rag_pending = bool(docs_input)" in setup_source

    confirm_source = inspect.getsource(runtime._confirm_provider_selection)
    assert "rag_pending" in confirm_source
    assert inspect.iscoroutinefunction(session_orchestration.initialize_confirmed_rag)


def _deferred_rag_setup():
    from unittest.mock import MagicMock

    from agent.session.session_types import SessionSetup

    return SessionSetup(
        memory=MagicMock(),
        local_runtimes=[],
        isolation_warning=None,
        vectorstore=None,
        docs_input="/work/rag",
        is_rag_active=False,
        rag_signature=None,
        rag_last_check=0.0,
        skills_folder_input="",
        loaded_skills={},
        mode_label="[info]Agent[/info]",
        session_id="session_test",
        network_consent_state={},
        thinking_enabled=False,
        thinking_effort="medium",
        permission_mode="auto",
        configuration=MagicMock(),
        rag_pending=True,
        rag_detail="index pending confirmation",
    )


async def _run_select_provider(monkeypatch, confirm_result):
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    import agent.runtime as agent
    from agent.session.session_provider_selection import select_provider

    order: list[str] = []
    seen: dict[str, object] = {}

    async def fake_choose(**kwargs):
        return SimpleNamespace(
            provider_type="local",
            selected_model="local-model",
            capabilities={"tools": True},
            llm=object(),
            llm_with_tools=object(),
            tools_list=[],
            selected_local_runtime=SimpleNamespace(name="Ollama"),
            include_private_context=False,
            startup_memory_context="",
            chat_history=[],
            context_summary="",
            session_summary_saved=False,
            available_models=["local-model"],
            rag_state=None,
        )

    async def fake_confirm(**kwargs):
        order.append("confirm")
        seen.update(kwargs)
        return confirm_result

    async def fake_initialize(**kwargs):
        order.append("initialize")
        seen.update(kwargs)
        return (object(), True, "signature", None, 1.0)

    async def fake_finalize(
        *,
        selection,
        rag_task,
        docs_input,
        vectorstore,
        is_rag_active,
        rag_signature,
        rag_last_check,
    ):
        return vectorstore, is_rag_active, rag_signature, rag_last_check, rag_task

    monkeypatch.setattr(agent, "_choose_provider", fake_choose)
    monkeypatch.setattr(agent, "_confirm_provider_selection", fake_confirm)
    monkeypatch.setattr(agent, "_initialize_confirmed_rag", fake_initialize)
    monkeypatch.setattr(agent, "_finalize_selected_rag", fake_finalize)

    selected = await select_provider(
        verbose_startup=False,
        preference=SimpleNamespace(online_preference=None, online_selection=None),
        memory=MagicMock(),
        local_runtimes=[],
        isolation_warning=None,
        thinking_enabled=False,
        thinking_effort="medium",
        permission_mode="auto",
        loaded_skills={},
        mode_label="[info]Agent[/info]",
        is_rag_active=False,
        vectorstore=None,
        rag_signature=None,
        rag_last_check=0.0,
        rag_task=None,
        session_id="session_test",
        skills_folder_input="",
        docs_input="/work/rag",
        non_interactive=False,
        interactive=True,
        input_provider=lambda _prompt: "y",
        setup=_deferred_rag_setup(),
    )
    return selected, order, seen


@pytest.mark.asyncio
async def test_select_provider_loads_rag_only_after_confirmation(monkeypatch):
    confirmed = (
        "Local (Ollama)",
        "local",
        "local-model",
        {"tools": True},
        object(),
        object(),
        [],
    )

    selected, order, seen = await _run_select_provider(monkeypatch, confirmed)

    assert order.index("confirm") < order.index("initialize")
    assert seen["rag_pending"] is True
    assert selected is not None
    assert selected.setup.rag_pending is False
    assert selected.setup.is_rag_active is True
    assert selected.setup.rag_detail == ""
    assert selected.setup.mode_label == "[info]Private Agent[/info]"


@pytest.mark.asyncio
async def test_select_provider_skips_rag_when_reconfiguring(monkeypatch):
    selected, order, _seen = await _run_select_provider(monkeypatch, None)

    assert selected == "reconfigure"
    assert "initialize" not in order
