"""Permission policy helpers for agent tool calls."""

import asyncio
import contextlib
import difflib
import fnmatch
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from rich.markup import escape

MUTATING_TOOL_NAMES = frozenset(
    {
        "edit_local_file",
        "apply_workspace_patch",
        "rename_workspace_file",
        "delete_workspace_file",
        "run_shell_command",
        "start_background_process",
        "stop_background_process",
        "download_web_file",
        "delete_chat_history_from_sqlite",
        "delete_chat_history_entry_from_sqlite",
        "create_skill",
        "delete_personal_todo",
        "delete_calendar_event",
        "send_email",
        "run_project_unit_tests",
        "checkpoint_code_task",
        "finalize_code_task",
    }
)
MONITORED_COMMAND_TOOL_NAMES = frozenset(
    {
        "run_shell_command",
        "start_background_process",
        "run_project_unit_tests",
        "checkpoint_code_task",
        "finalize_code_task",
    }
)
FULL_MODE_WARNING = (
    "Full mode approves every tool call for the rest of this session: file "
    "writes, shell commands, Git operations and stored-data changes run "
    "without another prompt. Internet access still needs a one-time approval "
    "when the model first requests it."
)
CODING_ACCESS_LEVELS = {
    "full_hitl": (
        "Full workspace access — network-enabled commands; ask before every tool action"
    ),
    "full_governed": (
        "Full workspace access — network-enabled commands; ask before edits and commands"
    ),
    "full_monitored": (
        "Full workspace access — network-enabled commands; approve and monitor each command"
    ),
    "isolated_governed": (
        "Isolated workspace copy — read freely; ask before edits and commands"
    ),
    "isolated_hitl": ("Fully isolated workspace copy — ask before every tool action"),
}


def tool_needs_permission(
    name: str,
    permission_mode: str,
    *,
    network_authorized: bool,
    network_tool_names: frozenset[str],
    mcp_tool_names: set[str],
    mcp_auto_approve_tools: Any,
) -> bool:
    if permission_mode == "monitored":
        return (
            name in MONITORED_COMMAND_TOOL_NAMES
            or name in mcp_tool_names
            and name not in mcp_auto_approve_tools
        )
    if permission_mode == "full":
        return False
    if permission_mode == "manual":
        return name not in network_tool_names or not network_authorized
    return (
        name in MUTATING_TOOL_NAMES
        or ("media" in name.lower() and "download" in name.lower())
        or name in mcp_tool_names
        and name not in mcp_auto_approve_tools
    )


def select_coding_access_level(
    console: Any,
    is_interactive: Callable[[], bool],
) -> str:
    """Ask how a coding plan may access its selected workspace."""
    if not is_interactive():
        return "isolated_governed"
    choices = tuple(CODING_ACCESS_LEVELS.items())
    from ui.menu import select_menu

    selection = select_menu(
        "Coding Workspace Access",
        [
            (str(index), description)
            for index, (_, description) in enumerate(choices, 1)
        ],
        console=console,
        default="4",
        prompt="Choose workspace access",
    )
    try:
        choice = int(selection) if selection else 4
    except ValueError:
        console.print("[warning]Invalid choice; using isolated workspace.[/warning]")
        choice = 4
    if not 1 <= choice <= len(choices):
        console.print("[warning]Invalid choice; using isolated workspace.[/warning]")
        choice = 4
    return choices[choice - 1][0]


def coding_permission_mode(access_level: str) -> str:
    """Translate a reviewed workspace level into the per-task tool policy."""
    return {
        "full_hitl": "manual",
        "full_governed": "auto",
        "full_monitored": "monitored",
        "isolated_governed": "auto",
        "isolated_hitl": "manual",
    }.get(access_level, "auto")


def coding_uses_isolated_copy(access_level: str) -> bool:
    return access_level not in {"full_hitl", "full_governed", "full_monitored"}


def coding_allows_command_network(access_level: str) -> bool:
    return access_level in {"full_hitl", "full_governed", "full_monitored"}


def _permission_rule_for_tool(name: str, safe_args: Any) -> str:
    """Build a permission rule that matches this tool call."""
    target = _permission_rule_target(
        name, safe_args if isinstance(safe_args, dict) else {}
    )
    target = target.strip()
    if target:
        return f"{name}({target})"
    return name


def _approval_diff(name: str, safe_args: Any) -> str | None:
    """Return a coloured unified diff for edit-like tool calls, if possible."""
    if not isinstance(safe_args, dict):
        return None
    old_key = next(
        (key for key in ("old_text", "old_string", "before") if key in safe_args),
        None,
    )
    new_key = next(
        (
            key
            for key in ("new_text", "new_string", "after", "content")
            if key in safe_args
        ),
        None,
    )
    if old_key is None or new_key is None:
        return None
    old_text = str(safe_args.get(old_key, ""))
    new_text = str(safe_args.get(new_key, ""))
    if old_text == new_text:
        return None
    diff_lines = difflib.unified_diff(
        old_text.splitlines(),
        new_text.splitlines(),
        fromfile=f"{name}: before",
        tofile=f"{name}: after",
        lineterm="",
    )
    rendered = []
    for line in diff_lines:
        # File content is untrusted: unescaped brackets would restyle the diff
        # or raise MarkupError on a value like [not-a-style].
        line = escape(line)
        if line.startswith("+++") or line.startswith("---"):
            rendered.append(f"[bold]{line}[/bold]")
        elif line.startswith("@@"):
            rendered.append(f"[info]{line}[/info]")
        elif line.startswith("+"):
            rendered.append(f"[success]{line}[/success]")
        elif line.startswith("-"):
            rendered.append(f"[error]{line}[/error]")
        else:
            rendered.append(line)
    return "\n".join(rendered) if rendered else None


def add_project_permission_rule(rule: str, workspace_root: Any = None) -> bool:
    """Persist an allow rule in the project config and the active rule list."""
    try:
        from config import discover_project_config_paths

        paths = discover_project_config_paths(workspace_root)
        path = next((item for item in paths if item.is_file()), None)
        if path is None:
            path = (
                paths[0] if paths else Path.cwd() / ".private_agent" / "settings.json"
            )
        existing: dict[str, Any] = {}
        if path.is_file():
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    existing = loaded
            except json.JSONDecodeError, OSError, ValueError:
                existing = {}
        permissions = existing.setdefault("permissions", {})
        if not isinstance(permissions, dict):
            permissions = {}
            existing["permissions"] = permissions
        allow_rules = permissions.setdefault("allow", [])
        if not isinstance(allow_rules, list):
            allow_rules = []
            permissions["allow"] = allow_rules
        if rule not in allow_rules:
            allow_rules.append(rule)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(existing, indent=4) + "\n", encoding="utf-8")
        try:
            import config as config_module

            if rule not in config_module.PERMISSION_ALLOW_RULES:
                config_module.PERMISSION_ALLOW_RULES.append(rule)
        except Exception:  # noqa: BLE001 - in-memory rule refresh is best effort
            import logging

            from utils.run_logging import RUN_LOGGER, log_event

            log_event(
                RUN_LOGGER,
                "permission_rule_refresh_failed",
                level=logging.DEBUG,
                exc_info=True,
            )
        return True
    except Exception:  # noqa: BLE001 - persisting a project allow rule must not crash approval
        return False


class PromptReader(Protocol):
    """A blocking interactive read; run it off the event loop."""

    def __call__(self, prompt: str) -> str: ...


async def read_prompt(
    prompt: str, *, console: Any, reader: PromptReader | None = None
) -> str:
    """Read one interactive prompt without blocking the event loop.

    ``console.input`` blocks its thread until the user answers. On the event
    loop that also stalls heartbeats, cancellation and every other turn while
    the prompt is pending, so the read runs through ``asyncio.to_thread``. The
    prompt text and the caller's handling of the answer are unchanged.
    """
    read: PromptReader = reader if reader is not None else console.input
    return await asyncio.to_thread(read, prompt)


def _render_tool_approval(
    *,
    console: Any,
    name: str,
    description: str,
    safe_args: Any,
    diff: str | None,
) -> str:
    """Print the approval panel and return the prompt to read."""
    console.print("[bold info][Tool Approval][/bold info]")
    console.print(f"Tool: {name}")
    if description:
        console.print(f"Purpose: {description}")
    if isinstance(safe_args, dict) and safe_args:
        console.print("Arguments:")
        for key, value in safe_args.items():
            console.print(f"  {key}: {value}")
    rendered_diff = diff if diff is not None else _approval_diff(name, safe_args)
    if rendered_diff:
        console.print(rendered_diff)
    return (
        "[warning]Approve tool '"
        + name
        + "'? "
        + (description or "")
        + "\nRun? [y/N/a (session)/p (project)]: [/warning]"
    )


def _approval_decision(
    answer: str,
    *,
    name: str,
    rule: str,
    session_callback: Any,
    on_always_allow_project: Any,
) -> bool:
    """Apply a y/N/a/p answer; ``a`` and ``p`` also register allow rules."""
    approval = answer.strip().lower()
    if approval in {"a", "session", "s", "always"}:
        if session_callback is not None:
            with contextlib.suppress(Exception):
                session_callback(name)
        return True
    if approval in {"p", "project", "pr"}:
        with contextlib.suppress(Exception):
            on_always_allow_project(rule)
        if session_callback is not None:
            with contextlib.suppress(Exception):
                session_callback(name)
        return True
    return approval in {"y", "yes", "run"}


async def prompt_tool_approval(
    *,
    console: Any,
    name: str,
    description: str,
    safe_args: Any,
    on_always_allow: Any = None,
    on_always_allow_session: Any = None,
    on_always_allow_project: Any = None,
    diff: str | None = None,
    reader: PromptReader | None = None,
) -> bool:
    """Prompt the user for approval of a tool call.

    Returns ``True`` when the user approves.  ``a``/``session`` approves and
    registers the tool for the rest of the session; ``p``/``project`` also
    persists an allow rule for the project. The read runs off the event loop.
    """
    session_callback = on_always_allow_session or on_always_allow
    if on_always_allow_project is None:

        def on_always_allow_project(rule):
            add_project_permission_rule(rule)

    rule = _permission_rule_for_tool(name, safe_args)
    from ui.chat_screen import active_chat_screen

    screen = active_chat_screen() if reader is None else None
    with screen.console_prompt() if screen is not None else contextlib.nullcontext():
        prompt = _render_tool_approval(
            console=console,
            name=name,
            description=description,
            safe_args=safe_args,
            diff=diff,
        )
        answer = await read_prompt(prompt, console=console, reader=reader)
    return _approval_decision(
        answer,
        name=name,
        rule=rule,
        session_callback=session_callback,
        on_always_allow_project=on_always_allow_project,
    )


async def confirm_full_permission_mode(
    console: Any,
    is_interactive: Callable[[], bool],
    *,
    reader: PromptReader | None = None,
) -> bool:
    """Return True only after the user explicitly confirms entering full mode.

    Full mode disables the approval funnel for the rest of the session, so it
    takes a deliberate typed confirmation rather than one menu keypress. A
    non-interactive session cannot give that confirmation and is refused. The
    read runs off the event loop.
    """
    if not is_interactive():
        console.print(
            "[error]Full permission mode needs interactive confirmation; "
            "continuing in 'auto' mode instead.[/error]"
        )
        return False
    console.print("[bold warning][Permission Mode: Full][/bold warning]")
    console.print(f"[warning]{FULL_MODE_WARNING}[/warning]")
    answer = await read_prompt(
        "[warning]Type 'yes' to run this session without further tool "
        "approvals: [/warning]",
        console=console,
        reader=reader,
    )
    return answer.strip().lower() == "yes"


async def enforce_full_mode_confirmation(
    mode: str,
    console: Any,
    is_interactive: Callable[[], bool],
    *,
    reader: PromptReader | None = None,
) -> str:
    """Downgrade ``full`` to ``auto`` unless the user explicitly confirmed it."""
    if mode != "full":
        return mode
    confirmed = await confirm_full_permission_mode(
        console, is_interactive, reader=reader
    )
    return "full" if confirmed else "auto"


def select_permission_mode(
    configured: str,
    console: Any,
    is_interactive: Callable[[], bool],
) -> str:
    labels = {
        "manual": "Manual — ask before every tool action",
        "auto": "Auto — read/search freely; ask before edits and command execution",
        "full": "Full — approve all tool calls for this session",
    }
    if not is_interactive():
        return configured
    from ui.menu import select_menu

    chosen = select_menu(
        "Agent Permission Mode",
        [(mode, labels[mode]) for mode in ("manual", "auto", "full")],
        console=console,
        default=configured,
        prompt="Choose permission mode",
    )
    return chosen or configured


def _request_summary(tool_name: str, tool_args: dict[str, Any]) -> str:
    if tool_name == "fetch_current_location":
        return "approximate location lookup from this machine's public IP address"
    if tool_name == "get_weather":
        place = tool_args.get("location") or "current location (public IP lookup)"
        return f"weather for {place} on {tool_args.get('date') or 'today'}"
    return (
        tool_args.get("query") or tool_args.get("url") or "request details unavailable"
    )


async def authorize_network_research(
    tool_name: str,
    tool_args: dict[str, Any],
    *,
    permission_mode: str,
    enabled: bool,
    consent_policy: str,
    internet_check: Callable[[], bool],
    console: Any,
    is_interactive: Callable[[], bool],
    session_consent_state: dict[str, bool] | None = None,
    prompt_reader: PromptReader | None = None,
) -> tuple[bool, str]:
    """Require live connectivity and consent before an external request.

    Every prompt is read off the event loop (see ``read_prompt``) so a pending
    answer does not stall the turn while the user decides.
    """
    if not enabled:
        return False, "Online research is disabled in configuration."

    if not internet_check():
        if not is_interactive():
            return False, (
                "Internet connectivity is unavailable. Offline evidence may be "
                "incomplete; no web request was made."
            )
        choice = (
            (
                await read_prompt(
                    "[warning]Internet is unavailable. Restore access and retry (r), "
                    "continue with incomplete offline data (c), or cancel (x)? [/warning]",
                    console=console,
                    reader=prompt_reader,
                )
            )
            .strip()
            .lower()
        )
        if choice == "r":
            if not internet_check():
                return False, (
                    "Internet connectivity is still unavailable. No web request "
                    "was made; offline evidence may be incomplete."
                )
        elif choice == "c":
            return False, (
                "The user chose to continue without online research. Offline "
                "evidence may be incomplete; do not claim current facts were verified."
            )
        else:
            return False, "Online research was cancelled by the user."

    if consent_policy == "never":
        return False, "Online research is disabled by the configured consent policy."
    session_consent_state = (
        session_consent_state if session_consent_state is not None else {}
    )
    if permission_mode == "full":
        # Full mode approves tool calls, but reaching the internet is a separate
        # decision. Ask once for the session and remember the answer.
        if session_consent_state.get("granted", False):
            return True, ""
        if session_consent_state.get("denied", False):
            return False, (
                "Internet access was declined for this session; no request was made."
            )
        if not is_interactive():
            return False, (
                "Internet access requires interactive approval in full mode; "
                "no request was made."
            )
        request_summary = _request_summary(tool_name, tool_args)
        choice = (
            (
                await read_prompt(
                    "[warning]Full permission mode does not include internet access. "
                    f"'{tool_name}' will send this to an external service: "
                    f"{request_summary}\nAllow internet access for the rest of this "
                    "session? \\[y/N]: [/warning]",
                    console=console,
                    reader=prompt_reader,
                )
            )
            .strip()
            .lower()
        )
        if choice != "y":
            session_consent_state["denied"] = True
            return False, "Internet access was not approved; no request was made."
        session_consent_state["granted"] = True
        return True, ""
    needs_session_consent = (
        consent_policy == "session" and not session_consent_state.get("granted", False)
    )
    needs_per_request_consent = consent_policy == "ask"
    if needs_session_consent or needs_per_request_consent:
        if not is_interactive():
            return False, "Online search requires interactive user consent."
        request_summary = _request_summary(tool_name, tool_args)
        choice = (
            (
                await read_prompt(
                    f"[warning]'{tool_name}' will send this to an external service: "
                    f"{request_summary}\nProceed? \\[y/N]: [/warning]",
                    console=console,
                    reader=prompt_reader,
                )
            )
            .strip()
            .lower()
        )
        if choice != "y":
            return False, "Online research was not approved; use offline evidence only."
        if needs_session_consent:
            session_consent_state["granted"] = True
    elif permission_mode == "manual":
        if not is_interactive():
            return False, "Online search requires interactive user approval."
        request_summary = _request_summary(tool_name, tool_args)
        choice = (
            (
                await read_prompt(
                    f"[warning]Approve this '{tool_name}' action for the current request: "
                    f"{request_summary}\nProceed? \\[y/N]: [/warning]",
                    console=console,
                    reader=prompt_reader,
                )
            )
            .strip()
            .lower()
        )
        if choice != "y":
            return False, "Online research was not approved; no request was made."
    return True, ""


def _permission_rule_target(name: str, args: Any) -> str:
    if not isinstance(args, dict):
        return ""
    if name in {"run_shell_command", "start_background_process"}:
        return str(args.get("command", ""))
    for key in ("file_path", "path", "dir_path", "target_path"):
        if key in args and args.get(key) is not None:
            return str(args.get(key))
    return " ".join(str(value) for value in args.values())


def permission_rule_matches(rule: str, name: str, args: Any) -> bool:
    """Return True if a permission rule string matches a tool call."""
    rule = (rule or "").strip()
    match = re.match(r"^([A-Za-z0-9_]+)(?:\((.*)\))?$", rule)
    if not match:
        return False
    tool_name = match.group(1)
    if tool_name != name:
        return False
    arg_pattern = match.group(2)
    if arg_pattern is None:
        return True
    arg_pattern = arg_pattern.strip()
    if not arg_pattern:
        return True
    target = _permission_rule_target(name, args)
    return fnmatch.fnmatch(target, arg_pattern)


def evaluate_permission_rules(
    allow_rules: Any, deny_rules: Any, name: str, args: Any
) -> tuple[str | None, str | None]:
    """Return ("deny"/"allow", rule) if a rule matches, else (None, None)."""
    for rule in list(deny_rules or []):
        if permission_rule_matches(str(rule), name, args):
            return "deny", str(rule)
    for rule in list(allow_rules or []):
        if permission_rule_matches(str(rule), name, args):
            return "allow", str(rule)
    return None, None
