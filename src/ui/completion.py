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
_THINKING_COMMANDS = ("/thinking", "/think")


@dataclass(frozen=True, slots=True)
class Suggestion:
    """One completion: what to show, and the edit that applies it."""

    display: str
    start: int
    end: int
    replacement: str
    insertion: str = ""
    meta: str = ""


def _suggestion(
    text: str,
    *,
    display: str,
    start: int,
    end: int,
    replacement: str,
    meta: str = "",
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
    ) -> None:
        self.workspace_root = Path(workspace_root).resolve()
        self.commands = dict(commands or {})
        self.session_commands = dict(session_commands or {})
        self.custom_commands = dict(custom_commands or {})
        self.skills = dict(skills or {})
        self.limit = max(1, int(limit))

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
        suggestions: list[Suggestion] = [
            _suggestion(
                text,
                display=name,
                start=0,
                end=len(text),
                replacement=name,
                meta=description,
            )
            for name, description in self.commands.items()
            if name.startswith(text)
        ]
        suggestions.extend(
            _suggestion(
                text,
                display=name,
                start=0,
                end=len(text),
                replacement=name,
                meta="custom command",
            )
            for name in self.custom_commands
            if name.startswith(text)
        )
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
        thinking = command in _THINKING_COMMANDS
        values = _THINKING_ARGUMENTS if thinking else _EFFORT_ARGUMENTS
        meta = "thinking" if thinking else "effort"
        return tuple(
            _suggestion(
                text,
                display=f"{command} {value}",
                start=start,
                end=len(text),
                replacement=value,
                meta=meta,
            )
            for value in values
            if value.startswith(prefix)
        )[: self.limit]


__all__ = [
    "MAX_FILE_ENTRIES",
    "MAX_SUGGESTIONS",
    "CommandCompleter",
    "Suggestion",
    "file_suggestions",
]
