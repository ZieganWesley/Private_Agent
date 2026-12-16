import argparse
import logging
import os
import shutil
import sys
import time

from ui.console import apply_theme, console


def enforce_offline_environment() -> None:
    """Keep Hugging Face libraries from making network requests."""
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"


WINDOWS_UNSUPPORTED_MESSAGE = (
    "Private Agent supports Linux, macOS and WSL2 only; native Windows is not "
    "supported. Install WSL (https://learn.microsoft.com/windows/wsl/install) "
    "and run private-agent inside it."
)


def ensure_supported_platform() -> None:
    """Exit with a pointer to WSL when started on native Windows."""
    if sys.platform == "win32":
        console.print(
            f"[error][Unsupported platform] {WINDOWS_UNSUPPORTED_MESSAGE}[/error]"
        )
        raise SystemExit(1)


MINIMUM_TERMINAL_WIDTH = 80
MINIMUM_TERMINAL_HEIGHT = 24


def resolve_terminal_size() -> tuple[int, int]:
    """Resolve the current terminal screen size in columns and rows."""
    try:
        size = shutil.get_terminal_size()
        return int(getattr(size, "columns", 80) or 80), int(
            getattr(size, "lines", 25) or 25
        )
    except OSError, ValueError, TypeError:
        return 80, 25


def resolve_os() -> object:
    """Resolve the host operating system and platform details."""
    from platform_support import detect_platform

    return detect_platform()


def resolve_resources() -> dict[str, object]:
    """Resolve the machine resources available to the application."""
    from diagnostics.doctor import analyze_machine

    info = analyze_machine()
    width, height = resolve_terminal_size()
    return {
        "platform": info.get("platform"),
        "python": info.get("python"),
        "cpu_count": info.get("cpu_count"),
        "memory_gb": info.get("memory_gb"),
        "disk_free_gb": info.get("disk_free_gb"),
        "screen_width": width,
        "screen_height": height,
    }


def resolve_startup_environment() -> dict[str, object]:
    """Resolve OS, resources and screen size before the app starts."""
    return {
        "os": resolve_os(),
        "resources": resolve_resources(),
        "screen_size": resolve_terminal_size(),
    }


def resolve_libraries() -> dict[str, dict[str, list[str]]]:
    """Resolve the libraries present for each application purpose."""
    from diagnostics.doctor import resolve_libraries as _resolve_libraries

    return _resolve_libraries()


def ensure_supported_terminal_size(
    min_width: int = MINIMUM_TERMINAL_WIDTH,
    min_height: int = MINIMUM_TERMINAL_HEIGHT,
) -> bool:
    """Exit when the terminal is smaller than the application demands."""
    width, height = resolve_terminal_size()
    if width < min_width or height < min_height:
        console.print(
            "[error][Unsupported terminal] Private Agent needs a terminal of at "
            f"least {min_width} columns by {min_height} rows; found "
            f"{width} by {height}. Enlarge the window and try again.[/error]"
        )
        raise SystemExit(1)
    return True


# Backwards/alternative names.
ensure_minimum_screen_size = ensure_supported_terminal_size
ensure_terminal_size = ensure_supported_terminal_size
check_terminal_size = ensure_supported_terminal_size
minimum_screen_size_ok = ensure_supported_terminal_size


def list_saved_sessions(limit: int = 20) -> int:
    """Print saved session ids with activity, newest first."""
    import sqlite3

    from rich.table import Table

    memory = None
    try:
        from database import PersistentMemory

        memory = PersistentMemory()
        sessions = memory.list_sessions_with_metadata(limit=limit)
    except (ValueError, sqlite3.Error, OSError) as exc:
        console.print(
            f"[error][Session list] Could not read saved sessions: {exc}[/error]"
        )
        return 1
    finally:
        if memory is not None:
            memory.close()
    if not sessions:
        from ui.states import empty_state

        console.print(empty_state("No saved sessions yet."))
        return 0
    table = Table(title="Saved sessions")
    table.add_column("Session ID", overflow="fold")
    table.add_column("Messages", justify="right")
    table.add_column("Last activity")
    for session in sessions:
        table.add_row(
            str(session["session_id"]),
            str(session["messages"]),
            str(session["last_at"] or ""),
        )
    console.print(table)
    console.print(
        "[info][Session list][/info] Resume one with "
        "`private-agent --resume <SESSION ID>`."
    )
    return 0


def main():
    ensure_supported_platform()
    startup_environment = resolve_startup_environment()
    ensure_supported_terminal_size()
    libraries = resolve_libraries()
    enforce_offline_environment()
    parser = argparse.ArgumentParser(
        prog="private-agent",
        description="Run the local-first Private Agent CLI.",
    )
    parser.add_argument(
        "--verbose-startup",
        action="store_true",
        help="Show detailed startup diagnostics and configured paths.",
    )
    parser.add_argument(
        "--config",
        metavar="PATH",
        help="Use this configuration file instead of ~/.config/private_agent/conf "
        "(also settable with PRIVATE_AGENT_CONFIG).",
    )
    resume_group = parser.add_mutually_exclusive_group()
    resume_group.add_argument(
        "--continue",
        dest="continue_session",
        action="store_true",
        help="Resume the most recently saved session.",
    )
    resume_group.add_argument(
        "--resume",
        metavar="SESSION_ID",
        help="Resume a specific saved session (see --list-sessions).",
    )
    parser.add_argument(
        "--list-sessions",
        action="store_true",
        help="List saved sessions with their message counts and exit.",
    )
    parser.add_argument(
        "-p",
        "--prompt",
        metavar="PROMPT",
        help="Run a single prompt non-interactively and exit (headless mode).",
    )
    parser.add_argument(
        "--output",
        choices=("text", "json"),
        default="text",
        help="Output format for non-interactive mode (default: text).",
    )
    parser.add_argument(
        "--permission-mode",
        choices=("manual", "auto", "full", "monitored"),
        default=None,
        help="Permission mode for this run (default: configured).",
    )
    parser.add_argument(
        "--provider",
        metavar="NAME",
        default=None,
        help="Preferred local provider name (e.g. Ollama, LM Studio).",
    )
    parser.add_argument(
        "--model",
        metavar="NAME",
        default=None,
        help="Preferred model name; skips the model menu when available.",
    )
    parser.add_argument(
        "--mode",
        choices=("manual", "auto", "full", "monitored"),
        default=None,
        help="Permission mode for this run (alias for --permission-mode).",
    )
    parser.add_argument(
        "--workspace",
        metavar="PATH",
        default=None,
        help="Workspace root for the security sandbox; skips its prompt.",
    )
    parser.add_argument(
        "--sandbox-network",
        action="store_true",
        help="Allow network access for commands run in the OS sandbox "
        "(disabled by default).",
    )
    parser.add_argument(
        "--rag",
        metavar="PATH",
        default=None,
        help="RAG documents directory; skips its prompt.",
    )
    parser.add_argument(
        "--light",
        action="store_true",
        help="Use a light-terminal colour theme.",
    )
    parser.add_argument(
        "--doctor",
        action="store_true",
        help="Run dependency, environment and machine-resource diagnostics.",
    )
    parser.add_argument(
        "--dry-run",
        dest="dry_run",
        action="store_true",
        help="With --doctor, print the config diff the doctor would apply "
        "without writing it.",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable a redacted per-session JSONL debug log under "
        "~/.config/private_agent/logs for sharing with developers.",
    )
    parser.add_argument(
        "--debug-model",
        action="store_true",
        help="Use a stand-in model that asks you to type each assistant reply. "
        "Tools, permissions and the session flow stay the same as a normal run.",
    )
    args = parser.parse_args()
    if args.config:
        os.environ["PRIVATE_AGENT_CONFIG"] = args.config
    if args.light:
        os.environ["PRIVATE_AGENT_LIGHT"] = "1"
        apply_theme(light=True)
    if args.provider:
        os.environ["PRIVATE_AGENT_PROVIDER"] = args.provider
    if args.model:
        os.environ["PRIVATE_AGENT_MODEL"] = args.model
    if args.mode:
        os.environ["PRIVATE_AGENT_MODE"] = args.mode
    if args.workspace:
        os.environ["PRIVATE_AGENT_WORKSPACE"] = args.workspace
    if args.rag:
        os.environ["PRIVATE_AGENT_RAG"] = args.rag
    if args.sandbox_network:
        os.environ["PRIVATE_AGENT_SANDBOX_NETWORK"] = "1"
    if args.debug:
        os.environ["PRIVATE_AGENT_DEBUG"] = "1"
    if args.debug_model:
        from agent.providers.debug_model import (
            DEBUG_MODEL_FLAG_ENV,
            DEBUG_MODEL_NAME,
            DEBUG_PROVIDER_NAME,
        )

        os.environ[DEBUG_MODEL_FLAG_ENV] = "1"
        os.environ.setdefault("PRIVATE_AGENT_PROVIDER", DEBUG_PROVIDER_NAME)
        os.environ.setdefault("PRIVATE_AGENT_MODEL", DEBUG_MODEL_NAME)
    if args.verbose_startup:
        from ui.startup import startup_section

        _resources = startup_environment["resources"]
        _width, _height = startup_environment["screen_size"]
        console.print(
            startup_section(
                "Startup environment",
                (
                    ("OS", str(startup_environment["os"])),
                    ("CPU count", _resources.get("cpu_count")),
                    ("Memory (GB)", _resources.get("memory_gb")),
                    ("Disk free (GB)", _resources.get("disk_free_gb")),
                    ("Screen size", f"{_width}x{_height}"),
                ),
            )
        )
        for _purpose, _status in libraries.items():
            console.print(
                f"[info]{_purpose}:[/info] "
                f"available={len(_status.get('available', []))}, "
                f"missing={len(_status.get('missing', []))}"
            )
    if args.list_sessions:
        raise SystemExit(list_saved_sessions())
    if args.doctor:
        if args.dry_run:
            from diagnostics.doctor import doctor_dry_run

            raise SystemExit(doctor_dry_run())
        from diagnostics.doctor import doctor_interactive

        raise SystemExit(doctor_interactive())
    originals = []
    exit_code = 0
    from config import DEBUG_LOG_ENABLED
    from utils.run_logging import (
        RUN_LOGGER,
        LoggingConsoleAdapter,
        install_logging_console_adapter,
        log_event,
        start_debug_logging,
        stop_debug_logging,
    )

    try:
        startup_started = time.monotonic()
        log_path = start_debug_logging()
        if DEBUG_LOG_ENABLED and log_path is None:
            console.print(
                "[warning][Debug log] Logging is enabled but no file was created.[/warning]"
            )
        elif log_path is not None:
            console.print(f"[info][Debug log][/info] Writing run trace to {log_path}")
        from agent import run_agent_cli

        if log_path is not None:
            originals = install_logging_console_adapter(LoggingConsoleAdapter())
        log_event(RUN_LOGGER, "application.started")
        log_event(
            RUN_LOGGER,
            "application.startup_completed",
            elapsed_seconds=round(time.monotonic() - startup_started, 3),
        )
        non_interactive = bool(args.prompt)
        run_agent_cli(
            verbose_startup=args.verbose_startup,
            resume_session=args.resume,
            continue_session=args.continue_session,
            prompt=args.prompt,
            output=args.output,
            permission_mode=args.permission_mode or args.mode,
            non_interactive=non_interactive,
            interactive=not non_interactive,
            input_provider=(lambda *a, **k: "") if non_interactive else None,
        )
    except KeyboardInterrupt:
        console.print("\n[warning][Info] Interrupted by user.[/warning]")
    except EOFError:
        # stdin was closed at an interactive prompt (Ctrl+D), which is an
        # orderly exit rather than an unexpected crash.
        console.print("\n[warning][Info] Input closed; exiting.[/warning]")
    except RuntimeError as exc:
        log_event(
            RUN_LOGGER,
            "application.startup_failed",
            level=logging.ERROR,
            error_type=type(exc).__name__,
            exc_info=True,
        )
        console.print(f"[error][Startup error] {exc}[/error]")
        exit_code = 1
    except ValueError, OSError:
        log_event(
            RUN_LOGGER,
            "application.terminated_unexpectedly",
            level=logging.ERROR,
            exc_info=True,
        )
        raise
    finally:
        log_event(RUN_LOGGER, "application.exiting")
        if originals:
            from utils.run_logging import restore_logging_consoles

            restore_logging_consoles(originals)
        stop_debug_logging()
        console.print("[info][Info] Goodbye.[/info]")
        console.print()
    if exit_code:
        raise SystemExit(exit_code)


if __name__ == "__main__":
    main()
