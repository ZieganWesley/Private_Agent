"""Completion candidates shared by the CLI prompt and the chat input pane.

Both input surfaces complete the same things: the slash commands the session
loop dispatches, their short argument lists, the loaded skills, and workspace
files referenced with ``@``.  Keeping that catalogue here means the full-screen
pane and the ``prompt_toolkit`` prompt cannot drift apart, and the engine stays
pure: it returns frozen suggestions and never draws or reads the terminal.

A suggestion carries one edit for the screen (replace ``[start, end)`` with
``replacement``) and one insertion for ``prompt_toolkit`` (``insertion``, the
part of ``replacement`` that follows what the user already typed).
"""

from __future__ import annotations

import bisect
import re
from collections.abc import Mapping
from dataclasses import dataclass
from itertools import islice
from pathlib import Path
from typing import Any

MAX_SUGGESTIONS = 8
MAX_FILE_ENTRIES = 200

# A trailing "@path" fragment anywhere on the line, and a lone first word.
_AT_FRAGMENT = re.compile(r"(?<!\S)@(?P<path>\"[^\"]*\"?|'[^']*'?|[^\s]*)$")
_THINKING_ARGUMENTS = ("on", "off")
_EFFORT_ARGUMENTS = ("low", "medium", "high")
_THINKING_COMMANDS = ("/thinking",)
# Disabled commands that stay visible (struck through) in the input pane so
# users can see the capability exists but is unsupported by the endpoint.
_DISABLED_VISIBLE_COMMANDS = frozenset(("/thinking", "/effort"))


@dataclass(frozen=True, slots=True)
class Suggestion:
    """One completion: what to show, and the edit that applies it."""

    display: str
    start: int
    end: int
    replacement: str
    insertion: str = ""
    meta: str = ""
    disabled: bool = False


def _suggestion(
    text: str,
    *,
    display: str,
    start: int,
    end: int,
    replacement: str,
    meta: str = "",
    disabled: bool = False,
) -> Suggestion:
    """Build a suggestion whose insertion is the part not typed yet."""
    typed = text[start:end]
    insertion = (
        replacement[len(typed) :] if replacement.startswith(typed) else replacement
    )
    return Suggestion(
        display=display,
        start=start,
        end=end,
        replacement=replacement,
        insertion=insertion,
        meta=meta,
        disabled=disabled,
    )


def file_suggestions(
    workspace_root: Any,
    typed_path: str,
    *,
    text: str,
    start: int,
    marker: str = "@",
    directories_only: bool = False,
    limit: int = MAX_FILE_ENTRIES,
) -> tuple[Suggestion, ...]:
    """Return workspace files (or directories) under the typed fragment."""
    root = Path(workspace_root).resolve()
    cleaned = typed_path.replace("\\ ", " ")
    fragment = Path(cleaned) if cleaned else Path()
    if cleaned.endswith("/"):
        parent_fragment, name_prefix = fragment, ""
    elif fragment.name:
        parent_fragment, name_prefix = fragment.parent, fragment.name
    else:
        parent_fragment, name_prefix = fragment, ""
    try:
        parent = (root / parent_fragment).resolve()
        if not parent.is_relative_to(root) or not parent.is_dir():
            return ()
        entries = sorted(
            islice(parent.iterdir(), MAX_FILE_ENTRIES),
            key=lambda item: item.name.lower(),
        )
    except OSError:
        return ()

    suggestions: list[Suggestion] = []
    for entry in entries:
        if len(suggestions) >= limit:
            break
        if not entry.name.startswith(name_prefix):
            continue
        try:
            resolved = entry.resolve()
        except OSError:
            continue
        if not resolved.is_relative_to(root):
            continue
        is_directory = entry.is_dir()
        if directories_only and not is_directory:
            continue
        completed = str(parent_fragment / entry.name) + ("/" if is_directory else "")
        suggestions.append(
            _suggestion(
                text,
                display=f"{marker}{completed}",
                start=start,
                end=len(text),
                replacement=f"{marker}{completed}",
                meta="directory" if is_directory else "workspace file",
            )
        )
    return tuple(suggestions)


class CommandCompleter:
    """Build completions for one input line from a fixed command catalogue."""

    def __init__(
        self,
        workspace_root: Any,
        *,
        commands: Mapping[str, str] | None = None,
        session_commands: Mapping[str, str] | None = None,
        custom_commands: Mapping[str, str] | None = None,
        skills: Mapping[str, Any] | None = None,
        limit: int = MAX_SUGGESTIONS,
        disabled_commands: frozenset[str] | set[str] | None = None,
        supported_efforts: tuple[str, ...] | list[str] | set[str] | None = None,
    ) -> None:
        self.workspace_root = Path(workspace_root).resolve()
        self.commands = dict(commands or {})
        self.session_commands = dict(session_commands or {})
        self.custom_commands = dict(custom_commands or {})
        self.skills = dict(skills or {})
        self.limit = max(1, int(limit))
        self.disabled_commands = frozenset(disabled_commands or ())
        self.supported_efforts = (
            frozenset(str(e).lower() for e in supported_efforts)
            if supported_efforts
            else None
        )
        self._sorted_commands = sorted(self.commands)
        self._sorted_custom_commands = sorted(self.custom_commands)

    def suggestions(self, text: str) -> tuple[Suggestion, ...]:
        """Return every completion that applies to the line, best first."""
        if not text or not text.strip():
            return ()
        if text.startswith("/add "):
            start = len("/add ")
            return file_suggestions(
                self.workspace_root,
                text[start:],
                text=text,
                start=start,
                marker="",
                directories_only=True,
                limit=self.limit,
            )
        for command in ("/skills", *_THINKING_COMMANDS, "/effort"):
            if text.startswith(f"{command} "):
                return self._argument_suggestions(text, command)
        if text.startswith("/") and " " not in text:
            # A command that takes arguments, typed in full without a trailing
            # argument, completes to its first argument instead of re-echoing the
            # command (which would be a Tab no-op).  Commands without arguments
            # keep the existing auto-fill behaviour.
            if text in {"/skills", *_THINKING_COMMANDS, "/effort"}:
                suggestions = self._first_argument_suggestions(text)
                if suggestions:
                    return suggestions
                return self._slash_command_suggestions(text)
            return self._slash_command_suggestions(text)
        word = text.strip()
        if word and " " not in word and not word.startswith(("@", "/")):
            return self._session_command_suggestions(text, word)
        match = _AT_FRAGMENT.search(text)
        if match is not None:
            return file_suggestions(
                self.workspace_root,
                match.group("path"),
                text=text,
                start=match.start(),
                limit=self.limit,
            )
        return ()

    def _slash_command_suggestions(self, text: str) -> tuple[Suggestion, ...]:
        suggestions: list[Suggestion] = []
        start_index = bisect.bisect_left(self._sorted_commands, text)
        for name in self._sorted_commands[start_index:]:
            if not name.startswith(text):
                break
            if (
                name in self.disabled_commands
                and name not in _DISABLED_VISIBLE_COMMANDS
            ):
                continue
            suggestions.append(
                _suggestion(
                    text,
                    display=name,
                    start=0,
                    end=len(text),
                    replacement=name,
                    meta=self.commands[name],
                    disabled=name in self.disabled_commands,
                )
            )
            if len(suggestions) >= self.limit:
                break
        if len(suggestions) < self.limit:
            start_index = bisect.bisect_left(self._sorted_custom_commands, text)
            for name in self._sorted_custom_commands[start_index:]:
                if not name.startswith(text):
                    break
                suggestions.append(
                    _suggestion(
                        text,
                        display=name,
                        start=0,
                        end=len(text),
                        replacement=name,
                        meta="custom command",
                    )
                )
                if len(suggestions) >= self.limit:
                    break
        return tuple(suggestions[: self.limit])

    def _session_command_suggestions(
        self, text: str, word: str
    ) -> tuple[Suggestion, ...]:
        return tuple(
            _suggestion(
                text,
                display=name,
                start=0,
                end=len(text),
                replacement=name,
                meta=description,
            )
            for name, description in self.session_commands.items()
            if name.startswith(word)
        )[: self.limit]

    def _argument_values(self, command: str) -> tuple[tuple[str, ...], str]:
        """The argument choices and hint label for one argument command."""
        if command == "/skills":
            return tuple(str(key) for key in self.skills), "skill"
        thinking = command in _THINKING_COMMANDS
        return (
            (_THINKING_ARGUMENTS, "thinking")
            if thinking
            else (_EFFORT_ARGUMENTS, "effort")
        )

    def _first_argument_suggestions(self, command: str) -> tuple[Suggestion, ...]:
        """Complete an argument command typed in full to its first argument."""
        if command in self.disabled_commands:
            return ()
        values, meta = self._argument_values(command)
        return tuple(
            _suggestion(
                command,
                display=f"{command} {value}",
                start=0,
                end=len(command),
                replacement=f"{command} {value}",
                meta=meta,
                disabled=(
                    command in self.disabled_commands
                    or (
                        command == "/effort"
                        and self.supported_efforts is not None
                        and value not in self.supported_efforts
                    )
                ),
            )
            for value in values
        )[: self.limit]

    def _argument_suggestions(self, text: str, command: str) -> tuple[Suggestion, ...]:
        start = len(command) + 1
        prefix = text[start:]
        if command == "/skills":
            suggestions = [
                _suggestion(
                    text,
                    display=f"/skills {key}",
                    start=start,
                    end=len(text),
                    replacement=str(key),
                    meta=str(getattr(skill, "name", "") or "skill"),
                )
                for key, skill in self.skills.items()
                if str(key).casefold().startswith(prefix.casefold())
            ]
            return tuple(suggestions[: self.limit])
        if command in self.disabled_commands:
            return ()
        thinking = command in _THINKING_COMMANDS
        values = _THINKING_ARGUMENTS if thinking else _EFFORT_ARGUMENTS
        meta = "thinking" if thinking else "effort"
        # Toggle-type commands: when the argument is already complete, offer
        # every state so a repeated Tab press flips to another state instead
        # of re-echoing the current line.
        if (thinking or command == "/effort") and prefix in values:
            idx = values.index(prefix)
            matching = list(values[idx + 1 :]) + list(values[: idx + 1])
        else:
            matching = [value for value in values if value.startswith(prefix)]
        return tuple(
            _suggestion(
                text,
                display=f"{command} {value}",
                start=start,
                end=len(text),
                replacement=value,
                meta=meta,
                disabled=(
                    command in self.disabled_commands
                    or (
                        command == "/effort"
                        and self.supported_efforts is not None
                        and value not in self.supported_efforts
                    )
                ),
            )
            for value in matching
        )[: self.limit]


__all__ = [
    "MAX_FILE_ENTRIES",
    "MAX_SUGGESTIONS",
    "CommandCompleter",
    "Suggestion",
    "file_suggestions",
]
