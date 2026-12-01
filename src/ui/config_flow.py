"""Interactive configuration shell for the production CLI matching PROD_UI.

The runtime already knows how to discover providers, validate paths, index RAG
documents and resolve sessions.  This module supplies the presentation around
those steps: provider readiness gate, progress banner, isolated step screens,
pre-chat summary, and the reconfigure decision.
"""

from __future__ import annotations

import sys
import time
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from rich.console import Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .console import resolve_style


class ConfigStep(StrEnum):
    """The four configuration steps in display order."""

    WORKSPACE = "workspace"
    RAG_RUNTIME = "rag_runtime"
    SESSION_PERMISSIONS = "session_permissions"
    PROVIDER_MODEL = "provider_model"


CONFIG_STEPS: tuple[ConfigStep, ...] = tuple(ConfigStep)

STEP_LABELS: dict[ConfigStep, str] = {
    ConfigStep.WORKSPACE: "Workspace",
    ConfigStep.RAG_RUNTIME: "RAG & Runtime",
    ConfigStep.SESSION_PERMISSIONS: "Session & Permissions",
    ConfigStep.PROVIDER_MODEL: "Provider & Model",
}


def terminal_config_capable(console: Any) -> bool:
    """Return whether the isolated configuration screens can own a terminal."""
    try:
        return bool(
            sys.stdin.isatty()
            and sys.stdout.isatty()
            and getattr(console, "is_terminal", False)
        )
    except AttributeError, OSError, ValueError:
        return False


def _as_step(step: ConfigStep | str) -> ConfigStep:
    if isinstance(step, ConfigStep):
        return step
    return ConfigStep(str(step))


def config_progress_banner(
    step: ConfigStep | str,
    *,
    completed: set[ConfigStep] | frozenset[ConfigStep] | tuple[ConfigStep, ...] = (),
    detail: str = "",
) -> Panel:
    """Return the completed / active / upcoming configuration banner."""
    active = _as_step(step)
    done = set(completed)
    badges: list[Text] = []
    for position, item in enumerate(CONFIG_STEPS, 1):
        label = f"{position}. {STEP_LABELS[item]}"
        if item in done and item != active:
            badges.append(Text(f"✓ {label}", style=resolve_style("border.success")))
        elif item == active:
            badges.append(Text(f"▸ {label}", style=resolve_style("accent")))
        else:
            badges.append(Text(label, style=resolve_style("muted")))
    body: list[Any] = [
        Text("⚙  Configuration under Process", style=resolve_style("border.warning")),
        Text("  ·  ").join(badges),
    ]
    if detail:
        body.append(Text(detail, style=resolve_style("muted")))
    return Panel(
        Group(*body),
        title=Text("Private Agent Setup", style="bold"),
        border_style=resolve_style("border.banner"),
        padding=(0, 1),
        expand=True,
    )


def provider_readiness_panel() -> Panel:
    """Return the provider readiness confirmation panel matching PROD_UI."""
    return Panel(
        Text(
            "Confirm if a local provider instance is running and active to use, "
            "or an online provider endpoint/key is ready to consume."
        ),
        title=Text("Provider Readiness", style=resolve_style("accent")),
        border_style=resolve_style("border.info"),
        padding=(0, 1),
        expand=True,
    )


def run_provider_readiness_gate(
    console: Any,
    *,
    font: str = "slant",
    input_fn: Any = None,
    sleep_fn: Any = time.sleep,
) -> bool:
    """Confirm once whether a local or online provider instance is ready."""
    from .startup import bye_banner, figlet_banner

    with _suppress_terminal_errors():
        console.clear()
    width = getattr(getattr(console, "size", None), "width", None)
    console.print(
        figlet_banner(
            title="Private Agent",
            subtitle="Local-first AI assistant · Provider readiness check",
            font=font,
            width=width,
        )
    )
    console.print(provider_readiness_panel())
    ask = input_fn if input_fn is not None else console.input
    try:
        answer = (
            str(
                ask(
                    "Is a local provider instance running/active or an online "
                    "provider ready to use? [Y/n]: "
                )
            )
            .strip()
            .lower()
        )
    except EOFError, KeyboardInterrupt:
        answer = "n"
    if answer in {"n", "no"}:
        with _suppress_terminal_errors():
            console.clear()
        console.print(bye_banner(font=font, width=width))
        if sleep_fn is not None:
            sleep_fn(3)
        return False
    return True


@dataclass
class ConfigurationController:
    """Own the four-step presentation without owning the actual setup work."""

    console: Any
    enabled: bool | None = None
    completed: set[ConfigStep] = field(default_factory=set)
    current: ConfigStep | None = None

    def __post_init__(self) -> None:
        if self.enabled is None:
            self.enabled = terminal_config_capable(self.console)

    def enter_step(
        self,
        step: ConfigStep | str,
        detail: str = "",
    ) -> None:
        """Show the isolated screen for one active step when a TTY is present."""
        active = _as_step(step)
        self.current = active
        if not self.enabled:
            return
        with _suppress_terminal_errors():
            self.console.clear()
        self.console.print(
            config_progress_banner(
                active,
                completed=self.completed,
                detail=detail,
            )
        )

    def complete_step(self, step: ConfigStep | str) -> None:
        """Mark a step complete so later banners show a check mark."""
        self.completed.add(_as_step(step))
        if self.current == _as_step(step):
            self.current = None

    def complete(self) -> None:
        """Mark every step complete and leave the step view."""
        self.completed.update(CONFIG_STEPS)
        self.current = None

    def finish(self) -> None:
        """Restore a normal terminal after configuration (best effort)."""
        self.current = None
        if self.enabled:
            with _suppress_terminal_errors():
                self.console.clear()


class _suppress_terminal_errors:
    """Tiny context manager avoiding a broad suppress around rendering."""

    def __enter__(self) -> None:
        return None

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        return exc_type is not None and issubclass(
            exc_type, (AttributeError, OSError, ValueError)
        )


def _rag_label(path: str, active: bool) -> str:
    if not path:
        return "disabled"
    return "active" if active else "inactive"


def build_configuration_summary(
    *,
    provider: str,
    model: str,
    permission: str,
    workspace: str,
    rag_path: str = "",
    rag_active: bool = False,
    session_id: str = "",
    mode: str = "agentic",
) -> Panel:
    """Return the pre-chat summary using the values the runtime actually chose."""
    rows = Table.grid(padding=(0, 2), expand=True)
    rows.add_column(style=resolve_style("key"), width=18, no_wrap=True)
    rows.add_column(style=resolve_style("value"), ratio=1, overflow="fold")
    rows.add_row(Text("Provider / Model"), Text(f"{provider} · {model}"))
    rows.add_row(Text("Permission Mode"), Text(str(permission)))
    rows.add_row(Text("Workspace"), Text(str(workspace)))
    rows.add_row(
        Text("Local RAG"),
        Text(f"{_rag_label(rag_path, rag_active)} · {rag_path or '—'}"),
    )
    rows.add_row(Text("Session"), Text(session_id or "new session"))
    rows.add_row(Text("Mode"), Text(str(mode)))
    return Panel(
        rows,
        title=Text("Configuration Complete — Ready for Chat", style="bold"),
        subtitle=Text(
            "Enter / y: open chat window · r: re-run config steps",
            style=resolve_style("muted"),
        ),
        border_style=resolve_style("border.success"),
        padding=(0, 1),
        expand=True,
    )


def confirm_enter_chat(
    console: Any,
    summary: Any,
    *,
    input_fn: Any = None,
) -> str:
    """Show the summary and return ``enter`` or ``reconfigure``."""
    with _suppress_terminal_errors():
        console.clear()
    console.print(summary)
    ask = input_fn if input_fn is not None else console.input
    while True:
        try:
            answer = (
                str(ask("Enter chat window now? (y=enter, r=reconfigure): "))
                .strip()
                .lower()
            )
        except EOFError, KeyboardInterrupt:
            return "enter"
        if answer in {"", "y", "yes", "enter"}:
            return "enter"
        if answer in {"r", "reconfigure"}:
            return "reconfigure"
        console.print(
            "[warning]Enter 'y' to start chat or 'r' to reconfigure.[/warning]"
        )


def resolve_workspace_path(
    console: Any,
    controller: ConfigurationController,
    *,
    flagged: str = "",
    project_workspace: Any = None,
    default: str = ".",
    invocation_root: Any,
    input_fn: Any = None,
) -> str:
    """Resolve the workspace path, opening the picker on an interactive TTY."""
    from pathlib import Path

    from platform_support import is_windows_mount_path

    controller.enter_step(
        ConfigStep.WORKSPACE,
        "Configure project workspace folder.",
    )
    if flagged:
        console.print(f"[success][Workspace flag][/success] Using {flagged}.")
        return str(flagged)
    if project_workspace is not None:
        selected = str(project_workspace)
    elif controller.enabled:
        from .directory_picker import pick_directory

        initial = Path(default) if default != "." else Path(invocation_root)
        selected = str(
            pick_directory(
                console,
                "Select Workspace Directory",
                initial,
                presets=[("Default WS", initial), ("Home", Path.home())],
                input_fn=input_fn,
            )
            or initial
        )
    else:
        selected = default
        if selected == ".":
            selected = (
                str(
                    (input_fn or console.input)(
                        "[info]Enter workspace root path for security sandbox "
                        "(Press Enter for current dir): [/info]"
                    )
                ).strip()
                or "."
            )
    if selected and is_windows_mount_path(selected):
        console.print(
            "[warning][WSL][/warning] Workspace is under a Windows drive mount "
            f"({selected}); file operations may be slow. Prefer a Linux "
            "filesystem path such as ~/projects."
        )
    return selected or "."


def resolve_rag_path(
    console: Any,
    controller: ConfigurationController,
    *,
    flagged: str = "",
    project_rag: Any = None,
    default: str = "",
    workspace: str = "",
    invocation_root: Any,
    input_fn: Any = None,
) -> str:
    """Resolve the RAG documents path with the same picker as the workspace."""
    from pathlib import Path

    from platform_support import is_windows_mount_path

    controller.enter_step(
        ConfigStep.RAG_RUNTIME,
        "Configure local RAG knowledge base and runtime.",
    )
    if flagged:
        console.print(f"[success][RAG flag][/success] Using {flagged}.")
        selected = str(flagged)
    elif project_rag is not None:
        selected = str(project_rag)
    elif controller.enabled:
        from .directory_picker import pick_directory

        initial = Path(default) if default else Path(invocation_root)
        picked = pick_directory(
            console,
            "Select RAG Documents Directory",
            initial,
            presets=[
                ("Default RAG", initial),
                ("Workspace", Path(workspace or initial)),
            ],
            input_fn=input_fn,
            allow_skip=True,
        )
        selected = str(picked) if picked is not None else ""
    elif default:
        selected = (
            str(
                (input_fn or console.input)(
                    "[warning]RAG documents directory "
                    f"(Enter to use configured path '{default}', or enter a "
                    "project-specific path): [/warning]"
                )
            ).strip()
            or default
        )
    else:
        selected = str(
            (input_fn or console.input)(
                "[warning]Enter knowledge base (KB) files directory path "
                "(Press Enter to skip): [/warning]"
            )
        ).strip()
    if selected and is_windows_mount_path(selected):
        console.print(
            "[warning][WSL][/warning] RAG documents are under a Windows drive "
            f"mount ({selected}); indexing may be slow. Prefer a Linux filesystem path."
        )
    return selected


def choose_session_for_configuration(
    console: Any,
    controller: ConfigurationController,
    memory: Any,
    *,
    interactive: bool,
    resume_session: str | None,
    continue_session: bool,
    input_fn: Any = None,
) -> str | None:
    """Offer the recent-session table when no explicit resume flag was used."""
    if not controller.enabled or not interactive or resume_session or continue_session:
        return resume_session
    from .session_picker import recent_sessions, select_recent_session

    return (
        select_recent_session(
            console,
            recent_sessions(memory),
            input_fn=input_fn,
        )
        or resume_session
    )


def provider_label_for(selection: Any) -> str:
    """Return the provider label shown on the summary and status ribbon."""
    runtime = getattr(selection, "selected_local_runtime", None)
    if getattr(selection, "provider_type", "") == "local" and runtime:
        return f"Local ({runtime.name})"
    return "Online"


def run_configuration_gate(
    console: Any,
    controller: ConfigurationController | None,
    *,
    provider: str,
    model: str,
    permission: str,
    workspace: str,
    rag_path: str,
    rag_active: bool,
    session_id: str,
    input_fn: Any = None,
) -> str:
    """Run the complete/reconfigure gate, or skip it outside a TTY."""
    if controller is None or not controller.enabled:
        return "enter"
    action = confirm_enter_chat(
        console,
        build_configuration_summary(
            provider=provider,
            model=model,
            permission=permission,
            workspace=workspace,
            rag_path=rag_path,
            rag_active=rag_active,
            session_id=session_id,
        ),
        input_fn=input_fn,
    )
    if action == "enter":
        controller.complete()
        controller.finish()
    return action


__all__ = [
    "CONFIG_STEPS",
    "STEP_LABELS",
    "ConfigStep",
    "ConfigurationController",
    "build_configuration_summary",
    "choose_session_for_configuration",
    "config_progress_banner",
    "confirm_enter_chat",
    "provider_label_for",
    "provider_readiness_panel",
    "resolve_rag_path",
    "resolve_workspace_path",
    "run_configuration_gate",
    "run_provider_readiness_gate",
    "terminal_config_capable",
]
