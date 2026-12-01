"""Configuration shell: banners, picker, session table and completion gate."""

from __future__ import annotations

import io

from rich.console import Console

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
    return Console(file=stream, width=100, no_color=True), stream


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
