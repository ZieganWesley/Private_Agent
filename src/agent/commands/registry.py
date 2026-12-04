"""Single source of truth for the CLI's command catalogue.

Every slash command and session command is described once in :data:`COMMANDS`.
The derived views (``SLASH_COMMANDS``, ``SESSION_COMMANDS``,
``FOOTER_COMMAND_ACTIONS`` and the help groups) are computed from that table so
a command can never exist in one place but not another.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Command:
    """One entry in the command catalogue."""

    name: str
    description: str
    group: str = "Other"
    action: str | None = None


# (name, description, group, action)
_RAW: tuple[tuple[str, str, str, str | None], ...] = (
    ("/help", "Show available commands and file-context syntax.", "Chat", "help"),
    ("/commands", "List all available slash commands.", "Chat", "help"),
    (
        "/doctor",
        "Run dependency, environment and machine-resource diagnostics.",
        "Other",
        None,
    ),
    ("/expand", "Show the full output of the most recent tool call.", "Other", None),
    (
        "/last",
        "Show the full output of the most recent tool call (/last [N]).",
        "Other",
        None,
    ),
    (
        "/list_tools",
        "List available tools, descriptions, and permission boundaries.",
        "Chat",
        None,
    ),
    (
        "/maintenance",
        "Review episodes, manage user-confirmed learning, and maintain SQLite/RAG.",
        "Memory",
        None,
    ),
    (
        "/context",
        "Show or clear queued folder context before the next request.",
        "Files",
        None,
    ),
    (
        "/plan",
        "Plan the next task and save its todo checklist in SQLite for review.",
        "Plans",
        None,
    ),
    (
        "/code",
        "Require an approved coding plan before the next request edits or runs commands.",
        "Plans",
        None,
    ),
    (
        "/add",
        "Add a workspace folder's text files to the next request's context.",
        "Files",
        None,
    ),
    (
        "/skills",
        "List available skills or select one for your next request.",
        "Other",
        None,
    ),
    (
        "/status",
        "Show current provider, model, permissions, workspace, and context state.",
        "Chat",
        "status",
    ),
    (
        "/undo",
        "Restore the files the last agent turn changed and rewind that turn.",
        "Chat",
        None,
    ),
    (
        "/tasks",
        "Inspect, approve, resume, pause, or cancel SQLite task plans.",
        "Plans",
        None,
    ),
    (
        "/steer",
        "Send an instruction during a running turn or active mission.",
        "Chat",
        None,
    ),
    ("/stop", "Stop the active mission or abort the current turn.", "Chat", None),
    ("/pause", "Pause the active mission and stop its current turn.", "Plans", "pause"),
    ("/resume", "Resume a paused mission from its current step.", "Plans", "resume"),
    (
        "/mission",
        "Run an agentic loop until the mission is verified complete.",
        "Plans",
        None,
    ),
    (
        "/thinking",
        "Enable or disable model thinking: /thinking on|off.",
        "Model",
        "thinking",
    ),
    ("/think", "Alias for /thinking on|off.", "Model", "thinking"),
    ("/effort", "Set thinking effort: /effort low|medium|high.", "Model", "effort"),
    ("/up", "Scroll the live conversation up one block.", "Chat", "scroll"),
    ("/down", "Scroll the live conversation down one block.", "Chat", "scroll"),
    ("/top", "Scroll the live conversation to its oldest block.", "Chat", "scroll"),
    ("/bottom", "Return the live conversation to the newest block.", "Chat", "scroll"),
    ("/think-status", "Show requested/effective thinking state.", "Chat", None),
    (
        "/hardware-status",
        "Show hardware details exposed by the selected local runtime.",
        "Model",
        None,
    ),
    (
        "/summarize",
        "Summarize this session now and store it in SQLite memory.",
        "Memory",
        None,
    ),
    (
        "/compact",
        "Compact the context window into a short working summary.",
        "Memory",
        None,
    ),
    ("/new", "Start a new conversation, clearing chat history.", "Other", None),
    ("/retry", "Resend the previous user request.", "Other", None),
    ("/export", "Export the current conversation to a Markdown file.", "Other", None),
    ("exit", "End the session and save its summary.", "Session", "exit"),
    ("switch", "Return to model selection.", "Model", "switch"),
)


COMMANDS: list[Command] = [Command(*row) for row in _RAW]


# Help-group membership (a command may appear in several groups).
_HELP_GROUP_MEMBERS: dict[str, list[str]] = {
    "Chat": [
        "/plan",
        "/code",
        "/thinking",
        "/think",
        "/effort",
        "/think-status",
        "/top",
        "/bottom",
        "/steer",
        "/stop",
        "/pause",
        "/resume",
        "/mission",
        "/summarize",
        "/compact",
        "/status",
        "/undo",
        "/help",
        "/list_tools",
    ],
    "Files": ["/add", "/context"],
    "Plans": ["/plan", "/code", "/tasks", "/mission", "/pause", "/resume"],
    "Memory": ["/summarize", "/compact", "/maintenance"],
    "Model": ["/thinking", "/think", "/effort", "/hardware-status", "switch"],
    "Session": ["exit", "switch"],
}


def _names(commands) -> set[str]:
    return {c.name for c in commands}


_SLASH = [c for c in COMMANDS if c.name.startswith("/")]
_SESSION = [c for c in COMMANDS if not c.name.startswith("/")]


SLASH_COMMANDS: dict[str, str] = {c.name: c.description for c in _SLASH}
SESSION_COMMANDS: dict[str, str] = {c.name: c.description for c in _SESSION}


FOOTER_COMMAND_ACTIONS: dict[str, str] = {
    c.name: c.action for c in COMMANDS if c.action
}


# Mutable disabled set shared by reference with interactive.py.
_DISABLED_COMMANDS: set[str] = set()


def set_disabled_commands(commands) -> None:
    """Replace the disabled-command set in place (keeps shared references)."""
    _DISABLED_COMMANDS.clear()
    _DISABLED_COMMANDS.update(commands or ())


def get_disabled_commands() -> set[str]:
    return _DISABLED_COMMANDS


def help_groups() -> dict[str, list[str]]:
    """Command groups shared by string help and the rich tree help."""
    names = {c.name for c in COMMANDS}
    result: dict[str, list[str]] = {}
    for group, members in _HELP_GROUP_MEMBERS.items():
        filtered = [m for m in members if m in names]
        result[group] = filtered
    return result


def resolve_footer_command(text: str) -> str | None:
    """Return the session-loop action for a footer command, if any."""
    stripped = (text or "").strip()
    if not stripped:
        return None
    name = stripped.split(None, 1)[0].lower()
    return FOOTER_COMMAND_ACTIONS.get(name)
