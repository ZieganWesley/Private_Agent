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
        Text("▸ Configuration under Process", style=resolve_style("border.warning")),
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
    except EOFError:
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


def _rag_label(path: str, active: bool, *, pending: bool = False) -> str:
    if not path:
        return "disabled"
    if pending:
        return "pending confirmation"
    return "active" if active else "inactive"


def _route_model(value: Any) -> str:
    """Return a model label from a string, mapping, or route object."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        for key in ("model", "name", "label", "id"):
            raw = value.get(key)
            if raw not in (None, ""):
                return str(raw).strip()
        return ""
    for attr in ("model", "name", "label", "id"):
        raw = getattr(value, attr, None)
        if raw not in (None, ""):
            return str(raw).strip()
    return str(value).strip()


def _route_active(value: Any, rag_active: bool, model: str) -> bool:
    """Infer whether an embedding/reranker route is active."""
    if isinstance(value, bool):
        return value
    if isinstance(value, dict):
        for key in ("active", "enabled", "available", "status"):
            if key in value:
                raw = value.get(key)
                if isinstance(raw, bool):
                    return raw
                text = str(raw or "").strip().lower()
                if text in {"active", "enabled", "available", "yes", "true"}:
                    return True
                if text in {
                    "inactive",
                    "disabled",
                    "unavailable",
                    "no",
                    "false",
                    "none",
                }:
                    return False
    if isinstance(value, str):
        text = value.strip().lower()
        if text in {"active", "enabled", "available", "yes", "true"}:
            return True
        if text in {"inactive", "disabled", "unavailable", "no", "false", "none", ""}:
            return False
    disabled = {"", "disabled", "none", "inactive", "n/a"}
    if model.strip().lower() in disabled:
        return False
    return bool(rag_active)


def _normalize_capabilities(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return dict(value)
    if value is None:
        return {}
    return {"value": value}


def _context_limit_from(capabilities: dict[str, Any], explicit: Any) -> Any:
    if explicit not in (None, ""):
        return explicit
    for key in (
        "context_window",
        "context_limit",
        "max_context",
        "max_context_tokens",
        "max_context_length",
        "loaded_context_length",
        "context_length",
    ):
        value = capabilities.get(key)
        if value not in (None, ""):
            return value
    return None


def _capability_text(capabilities: dict[str, Any]) -> str:
    """Render capability flags as compact icons plus a readable legend."""
    try:
        from .startup import CAPABILITY_ICONS, capability_icons
    except Exception:  # noqa: BLE001 - optional presentation helper
        return ""

    normalized: dict[str, Any] = {}
    # function_calls mirrors tools in the capability model; do not show an
    # unknown capability when the API already reported tool support.
    if capabilities.get("function_calls") is None:
        capabilities = dict(capabilities)
        capabilities["function_calls"] = capabilities.get("tools")
    for key, *_ in CAPABILITY_ICONS:
        raw = capabilities.get(key)
        if isinstance(raw, bool):
            normalized[key] = "yes" if raw else "no"
        elif raw is None:
            normalized[key] = "unknown"
        else:
            text = str(raw).strip().lower()
            if text in {"yes", "true", "supported", "available", "1"}:
                normalized[key] = "yes"
            elif text in {"unknown", "none", ""}:
                normalized[key] = "unknown"
            else:
                normalized[key] = "no"
    icons = capability_icons(normalized)
    legend = ", ".join(
        f"{key}={'yes' if normalized.get(key) == 'yes' else normalized.get(key, 'unknown')}"
        for key, *_ in CAPABILITY_ICONS
    )
    return f"{icons}  ({legend})"


def build_configuration_summary(
    *,
    provider: str,
    model: str,
    permission: str,
    workspace: str,
    rag_path: str = "",
    rag_active: bool = False,
    rag_pending: bool = False,
    session_id: str = "",
    mode: str | None = None,
    capabilities: Any = None,
    context_limit: Any = None,
    context_window: Any = None,
    max_context: Any = None,
    max_context_tokens: Any = None,
    embedding: Any = None,
    embedding_model: Any = None,
    embedding_route: Any = None,
    embedding_active: Any = None,
    embedding_enabled: Any = None,
    embedding_status: Any = None,
    reranker: Any = None,
    reranker_model: Any = None,
    rerank: Any = None,
    rerank_model: Any = None,
    reranker_route: Any = None,
    reranker_active: Any = None,
    reranker_enabled: Any = None,
    rerank_active: Any = None,
    reranker_status: Any = None,
    grouped: bool = True,
    **extra: Any,
) -> Panel:
    """Return the pre-chat summary using the values the runtime actually chose.

    ``capabilities``, embedding/reranker routes and context limits are grouped
    so API-reported state is visible instead of being scattered through the
    flat summary.  Unknown values are reported as inactive/unknown rather than
    omitted.
    """
    # Accept common aliases supplied by callers or tests.
    for key, value in extra.items():
        lowered = str(key).lower()
        if lowered in {"capabilities", "caps", "capability"}:
            capabilities = value
        elif lowered in {
            "context_limit",
            "context_window",
            "max_context",
            "max_context_tokens",
            "context",
        }:
            context_limit = value
        elif lowered in {"embedding", "embedding_model", "embedding_route"}:
            embedding = value
        elif lowered in {"embedding_active", "embedding_enabled", "embedding_status"}:
            embedding_active = value
        elif lowered in {
            "reranker",
            "reranker_model",
            "rerank",
            "rerank_model",
            "reranker_route",
        }:
            reranker = value
        elif lowered in {
            "reranker_active",
            "reranker_enabled",
            "rerank_active",
            "rerank_enabled",
            "reranker_status",
        }:
            reranker_active = value

    capabilities = _normalize_capabilities(capabilities)
    if context_limit in (None, ""):
        context_limit = context_window
    if context_limit in (None, ""):
        context_limit = max_context
    if context_limit in (None, ""):
        context_limit = max_context_tokens
    context_limit = _context_limit_from(capabilities, context_limit)

    embedding_source = embedding
    if embedding_source in (None, ""):
        embedding_source = embedding_model
    if embedding_source in (None, ""):
        embedding_source = embedding_route
    embedding_name = _route_model(embedding_source)
    embedding_state = _route_active(
        embedding_source if embedding_active is None else embedding_active,
        rag_active,
        embedding_name,
    )
    if embedding_active is not None:
        embedding_state = _route_active(embedding_active, rag_active, embedding_name)

    reranker_source = reranker
    if reranker_source in (None, ""):
        reranker_source = reranker_model
    if reranker_source in (None, ""):
        reranker_source = rerank
    if reranker_source in (None, ""):
        reranker_source = rerank_model
    if reranker_source in (None, ""):
        reranker_source = reranker_route
    reranker_name = _route_model(reranker_source)
    if reranker_active is not None:
        reranker_state = _route_active(reranker_active, rag_active, reranker_name)
    else:
        reranker_state = _route_active(reranker_source, rag_active, reranker_name)

    rows = Table.grid(padding=(0, 2), expand=True)
    rows.add_column(style=resolve_style("key"), width=18, no_wrap=True)
    rows.add_column(style=resolve_style("value"), ratio=1, overflow="fold")

    def add(label: str, value: Any) -> None:
        rows.add_row(
            Text(label), value if isinstance(value, Text) else Text(str(value))
        )

    def section(title: str) -> None:
        if not grouped:
            return
        rows.add_row(Text(""), Text(""))
        rows.add_row(Text(title, style=resolve_style("accent")), Text(""))

    section("Provider")
    add("Provider / Model", f"{provider} · {model}")
    if capabilities:
        add("Capabilities", _capability_text(capabilities))
    if context_limit not in (None, ""):
        add("Context limit", f"{context_limit} tokens (context window)")
    else:
        add("Context limit", "unknown (context window)")

    section("RAG & Retrieval")
    add(
        "Local RAG",
        f"{_rag_label(rag_path, rag_active, pending=rag_pending)} · {rag_path or '—'}",
    )
    add(
        "Embedding",
        f"{'active' if embedding_state else 'inactive'} · {embedding_name or '—'}",
    )
    add(
        "Reranker",
        f"{'active' if reranker_state else 'inactive'} · {reranker_name or '—'}",
    )

    section("Session & Permissions")
    add("Permission Mode", permission)
    add("Workspace", workspace)
    add("Session", session_id or "new session")
    resolved_mode = (
        mode if mode is not None else ("rag" if (rag_active or rag_pending) else "chat")
    )
    add("Mode", resolved_mode)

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
        except EOFError:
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
    rag_pending: bool = False,
    session_id: str,
    capabilities: Any = None,
    context_limit: Any = None,
    embedding: Any = None,
    embedding_active: Any = None,
    reranker: Any = None,
    reranker_active: Any = None,
    input_fn: Any = None,
    **extra: Any,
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
            rag_pending=rag_pending,
            session_id=session_id,
            capabilities=capabilities,
            context_limit=context_limit,
            embedding=embedding,
            embedding_active=embedding_active,
            reranker=reranker,
            reranker_active=reranker_active,
            **extra,
        ),
        input_fn=input_fn,
    )
    if action == "enter":
        # Keep the configuration screen (and its last log output) owned by
        # the runtime until the post-confirmation work is done, so those
        # logs cannot land on the chat page.  The caller finishes it with
        # ``finish_configuration_screen`` right before the chat starts.
        controller.complete()
    return action


def finish_configuration_screen(controller: ConfigurationController | None) -> None:
    """Leave the isolated configuration screens once, after confirmation work."""
    if controller is None or not controller.enabled:
        return
    controller.finish()


__all__ = [
    "CONFIG_STEPS",
    "STEP_LABELS",
    "ConfigStep",
    "ConfigurationController",
    "build_configuration_summary",
    "choose_session_for_configuration",
    "config_progress_banner",
    "confirm_enter_chat",
    "finish_configuration_screen",
    "provider_label_for",
    "provider_readiness_panel",
    "resolve_rag_path",
    "resolve_workspace_path",
    "run_configuration_gate",
    "run_provider_readiness_gate",
    "terminal_config_capable",
]
