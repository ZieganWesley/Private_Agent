import os
import sys

import pytest

import cli


def test_verbose_startup_flag_is_forwarded(monkeypatch):
    from agent import runtime
    from utils import run_logging

    received = []
    monkeypatch.setattr(sys, "argv", ["private-agent", "--verbose-startup"])
    monkeypatch.setattr(run_logging, "start_debug_logging", lambda: None)
    monkeypatch.setattr(run_logging, "log_event", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(run_logging, "stop_debug_logging", lambda: None)
    monkeypatch.setattr(
        runtime,
        "run_agent_cli",
        lambda **kwargs: received.append(kwargs),
    )

    cli.main()

    assert received == [
        {
            "verbose_startup": True,
            "resume_session": None,
            "continue_session": False,
            "prompt": None,
            "output": "text",
            "permission_mode": None,
            "non_interactive": False,
            "interactive": True,
            "input_provider": None,
        }
    ]


def test_resume_flags_are_forwarded(monkeypatch):
    from agent import runtime
    from utils import run_logging

    received = []
    monkeypatch.setattr(sys, "argv", ["private-agent", "--resume", "session_abc"])
    monkeypatch.setattr(run_logging, "start_debug_logging", lambda: None)
    monkeypatch.setattr(run_logging, "log_event", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(run_logging, "stop_debug_logging", lambda: None)
    monkeypatch.setattr(
        runtime, "run_agent_cli", lambda **kwargs: received.append(kwargs)
    )

    cli.main()

    assert received[0]["resume_session"] == "session_abc"
    assert received[0]["continue_session"] is False


def test_continue_flag_is_forwarded(monkeypatch):
    from agent import runtime
    from utils import run_logging

    received = []
    monkeypatch.setattr(sys, "argv", ["private-agent", "--continue"])
    monkeypatch.setattr(run_logging, "start_debug_logging", lambda: None)
    monkeypatch.setattr(run_logging, "log_event", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(run_logging, "stop_debug_logging", lambda: None)
    monkeypatch.setattr(
        runtime, "run_agent_cli", lambda **kwargs: received.append(kwargs)
    )

    cli.main()

    assert received[0]["continue_session"] is True
    assert received[0]["resume_session"] is None


def test_resume_and_continue_are_mutually_exclusive(monkeypatch):
    monkeypatch.setattr(
        sys, "argv", ["private-agent", "--resume", "session_a", "--continue"]
    )

    with pytest.raises(SystemExit) as exit_info:
        cli.main()

    assert exit_info.value.code == 2


def _patch_database(monkeypatch, database_path):
    from database import PersistentMemory

    monkeypatch.setattr(
        "database.PersistentMemory",
        lambda: PersistentMemory(str(database_path)),
    )


def test_list_sessions_prints_saved_sessions(monkeypatch, capsys, tmp_path):
    from database import PersistentMemory

    database_path = tmp_path / "sessions.sqlite"
    memory = PersistentMemory(str(database_path))
    memory.save_message("session_listed", "human", "hello")
    memory.close()

    _patch_database(monkeypatch, database_path)
    monkeypatch.setattr(sys, "argv", ["private-agent", "--list-sessions"])

    with pytest.raises(SystemExit) as exit_info:
        cli.main()

    assert exit_info.value.code == 0
    output = capsys.readouterr().out
    assert "session_listed" in output
    assert "--resume" in output


def test_list_sessions_reports_an_empty_database(monkeypatch, capsys, tmp_path):
    _patch_database(monkeypatch, tmp_path / "empty.sqlite")
    monkeypatch.setattr(sys, "argv", ["private-agent", "--list-sessions"])

    with pytest.raises(SystemExit) as exit_info:
        cli.main()

    assert exit_info.value.code == 0
    assert "No saved sessions yet" in capsys.readouterr().out


def test_list_sessions_does_not_start_the_agent(monkeypatch, tmp_path):
    from agent import runtime

    started = []
    _patch_database(monkeypatch, tmp_path / "empty.sqlite")
    monkeypatch.setattr(sys, "argv", ["private-agent", "--list-sessions"])
    monkeypatch.setattr(
        runtime, "run_agent_cli", lambda **_kwargs: started.append(True)
    )

    with pytest.raises(SystemExit):
        cli.main()

    assert started == []


def test_offline_environment_is_set_at_startup_not_import(monkeypatch):
    import importlib

    import config

    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    monkeypatch.delenv("TRANSFORMERS_OFFLINE", raising=False)

    importlib.reload(config)
    assert "HF_HUB_OFFLINE" not in os.environ
    assert "TRANSFORMERS_OFFLINE" not in os.environ

    cli.enforce_offline_environment()
    assert os.environ["HF_HUB_OFFLINE"] == "1"
    assert os.environ["TRANSFORMERS_OFFLINE"] == "1"


def test_native_windows_exits_with_wsl_message(monkeypatch, capsys):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "argv", ["private-agent"])

    with pytest.raises(SystemExit) as exit_info:
        cli.main()

    assert exit_info.value.code == 1
    assert "WSL" in capsys.readouterr().out.replace("\n", " ")


def test_posix_platforms_start_normally(monkeypatch):
    for platform_name in ("linux", "darwin"):
        monkeypatch.setattr(sys, "platform", platform_name)
        cli.ensure_supported_platform()


def test_config_flag_sets_config_path_environment(monkeypatch, tmp_path):
    from agent import runtime
    from utils import run_logging

    seen = []
    custom = str(tmp_path / "custom.conf")
    monkeypatch.delenv("PRIVATE_AGENT_CONFIG", raising=False)
    monkeypatch.setattr(sys, "argv", ["private-agent", "--config", custom])
    monkeypatch.setattr(run_logging, "start_debug_logging", lambda: None)
    monkeypatch.setattr(run_logging, "log_event", lambda *_a, **_k: None)
    monkeypatch.setattr(run_logging, "stop_debug_logging", lambda: None)
    monkeypatch.setattr(
        runtime,
        "run_agent_cli",
        lambda **_kwargs: seen.append(os.environ.get("PRIVATE_AGENT_CONFIG")),
    )

    cli.main()
    os.environ.pop("PRIVATE_AGENT_CONFIG", None)

    assert seen == [custom]


def test_end_of_input_at_a_startup_prompt_exits_cleanly(monkeypatch, capsys):
    from agent import runtime
    from utils import run_logging

    def closed_stdin(**_kwargs):
        raise EOFError

    monkeypatch.setattr(sys, "argv", ["private-agent"])
    monkeypatch.setattr(run_logging, "start_debug_logging", lambda: None)
    monkeypatch.setattr(run_logging, "log_event", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(run_logging, "stop_debug_logging", lambda: None)
    monkeypatch.setattr(runtime, "run_agent_cli", closed_stdin)

    cli.main()

    output = capsys.readouterr().out
    assert "Input closed; exiting." in output
    assert "Goodbye" in output


def test_goodbye_is_followed_by_a_blank_line(monkeypatch, capsys):
    from agent import runtime
    from utils import run_logging

    monkeypatch.setattr("sys.argv", ["private-agent"])
    monkeypatch.setattr(run_logging, "start_debug_logging", lambda: None)
    monkeypatch.setattr(run_logging, "log_event", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(run_logging, "stop_debug_logging", lambda: None)
    monkeypatch.setattr(runtime, "run_agent_cli", lambda **_kwargs: None)

    cli.main()

    assert "Goodbye.\n\n" in capsys.readouterr().out


def test_startup_banner_is_not_printed_separately(monkeypatch, capsys):
    from agent import runtime
    from utils import run_logging

    monkeypatch.setattr("sys.argv", ["private-agent"])
    monkeypatch.setattr(run_logging, "start_debug_logging", lambda: None)
    monkeypatch.setattr(run_logging, "log_event", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(run_logging, "stop_debug_logging", lambda: None)
    monkeypatch.setattr(runtime, "run_agent_cli", lambda **_kwargs: None)

    cli.main()

    assert "Local Inference & Tool Runtime" not in capsys.readouterr().out


def test_ui_check_flag_is_retired(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["private-agent", "--ui-check"])

    with pytest.raises(SystemExit) as exit_info:
        cli.main()

    assert exit_info.value.code == 2
    assert "unrecognized arguments: --ui-check" in capsys.readouterr().err


def test_documented_flag_aliases_are_accepted(monkeypatch, capsys):
    from agent import runtime
    from utils import run_logging

    received = []
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "private-agent",
            "--session",
            "session_alias",
            "--sandbox-allow-network",
            "--accessible",
            "--debug-log",
        ],
    )
    monkeypatch.setattr(run_logging, "start_debug_logging", lambda: None)
    monkeypatch.setattr(run_logging, "log_event", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(run_logging, "stop_debug_logging", lambda: None)
    monkeypatch.setattr(
        runtime, "run_agent_cli", lambda **kwargs: received.append(kwargs)
    )
    keys = (
        "PRIVATE_AGENT_SANDBOX_NETWORK",
        "PRIVATE_AGENT_ACCESSIBLE",
        "PRIVATE_AGENT_DEBUG",
    )
    try:
        cli.main()
        assert received[0]["resume_session"] == "session_alias"
        assert os.environ.get("PRIVATE_AGENT_SANDBOX_NETWORK") == "1"
        assert os.environ.get("PRIVATE_AGENT_ACCESSIBLE") == "1"
        assert os.environ.get("PRIVATE_AGENT_DEBUG") == "1"
    finally:
        for key in keys:
            os.environ.pop(key, None)


def test_headless_json_keeps_stdout_machine_readable(monkeypatch, capsys):
    import json

    from agent import runtime
    from ui import json_output
    from ui.console import console

    def run_json(**__kwargs):
        json_output.emit_event({"event": "session_start"})
        console.print("human startup line")
        json_output.emit_event({"response": "hello"})

    monkeypatch.setattr(
        sys, "argv", ["private-agent", "-p", "hello", "--output", "json"]
    )
    monkeypatch.setattr(runtime, "run_agent_cli", run_json)

    try:
        cli.main()
        captured = capsys.readouterr()
    finally:
        console.stderr = False

    stdout_lines = [line for line in captured.out.splitlines() if line.strip()]
    records = [json.loads(line) for line in stdout_lines]
    assert all(record["schema_version"] == 1 for record in records)
    assert any(record.get("event") == "session_start" for record in records)
    assert any(record.get("response") == "hello" for record in records)
    assert "human startup line" not in captured.out
    assert "human startup line" in captured.err
    assert "Goodbye." in captured.err
    assert console.stderr is False


def test_doctor_yes_flag_is_forwarded(monkeypatch):
    from diagnostics import doctor

    seen = {}
    monkeypatch.setattr(
        doctor, "doctor_interactive", lambda **kwargs: seen.update(kwargs) or 0
    )
    monkeypatch.setattr(sys, "argv", ["private-agent", "--doctor", "--yes"])

    with pytest.raises(SystemExit) as exit_info:
        cli.main()

    assert exit_info.value.code == 0
    assert seen == {"assume_yes": True}


def test_small_terminal_exits_before_starting(monkeypatch, capsys):
    from agent import runtime

    started = []
    monkeypatch.setattr(cli, "resolve_terminal_size", lambda: (79, 24))
    monkeypatch.setattr(sys, "argv", ["private-agent"])
    monkeypatch.setattr(
        runtime, "run_agent_cli", lambda **_kwargs: started.append(True)
    )

    with pytest.raises(SystemExit) as exit_info:
        cli.main()

    assert exit_info.value.code == 1
    output = " ".join(capsys.readouterr().out.split())
    assert "at least 80 columns by 24 rows" in output
    assert "found 79 by 24" in output
    assert started == []


def test_small_terminal_height_exits_before_starting(monkeypatch, capsys):
    monkeypatch.setattr(cli, "resolve_terminal_size", lambda: (80, 23))

    with pytest.raises(SystemExit) as exit_info:
        cli.ensure_supported_terminal_size()

    assert exit_info.value.code == 1
    output = " ".join(capsys.readouterr().out.split())
    assert "at least 80 columns by 24 rows" in output
    assert "found 80 by 23" in output


def test_minimum_terminal_size_is_accepted(monkeypatch):
    monkeypatch.setattr(cli, "resolve_terminal_size", lambda: (80, 24))

    assert cli.ensure_supported_terminal_size() is None


def test_terminal_above_minimum_is_accepted(monkeypatch):
    monkeypatch.setattr(cli, "resolve_terminal_size", lambda: (120, 40))

    assert cli.ensure_supported_terminal_size() is None


def test_resolve_startup_environment_reports_os_resources_and_screen_size(monkeypatch):
    from types import SimpleNamespace

    import diagnostics.doctor as doctor
    import platform_support

    monkeypatch.setattr(cli, "resolve_terminal_size", lambda: (120, 40))
    monkeypatch.setattr(
        doctor,
        "analyze_machine",
        lambda: {"cpu_count": 8, "memory_gb": 16.0, "disk_free_gb": 100.0},
    )
    monkeypatch.setattr(
        platform_support,
        "detect_platform",
        lambda: SimpleNamespace(name="Linux", machine="x86_64"),
    )

    environment = cli.resolve_startup_environment()

    assert environment["os"].name == "Linux"
    assert environment["cpu_count"] == 8
    assert environment["memory_gb"] == 16.0
    assert environment["disk_free_gb"] == 100.0
    assert environment["screen_size"] == (120, 40)
