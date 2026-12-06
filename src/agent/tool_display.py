"""Rendering and redaction of tool calls and results for the CLI."""

from __future__ import annotations

import re
import threading
from collections import deque
from pathlib import Path
from typing import Any

from langchain_core.messages import ToolMessage
from rich.console import Group, RenderableType
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

from config import (
    TOOL_ARGUMENT_PREVIEW_CHARS,
    TOOL_RESULT_PREVIEW_CHARS,
)

from .console import console, resolve_style

# Absolute paths printed in a tool result: they become terminal hyperlinks.
_PATH_TOKEN = re.compile(r"(?<![\w./~-])(~/[^\s\"'<>|]+|/[^\s\"'<>|]+)")
_TRAILING_PATH_PUNCTUATION = ".,;:)]}\"'"

_MAX_RECENT_TOOL_RESULTS = 20
_RECENT_TOOL_RESULTS: deque[tuple[str, str]] = deque(maxlen=_MAX_RECENT_TOOL_RESULTS)
_RESULTS_LOCK = threading.Lock()


def _redact_tool_arguments(value: Any) -> Any:
    if isinstance(value, dict):
        redacted = {}
        for key, item in value.items():
            if re.search(
                r"(password|secret|token|api.?key|authorization|credential)",
                str(key),
                re.IGNORECASE,
            ):
                redacted[key] = "[REDACTED]"
            else:
                redacted[key] = _redact_tool_arguments(item)
        return redacted
    if isinstance(value, list):
        return [_redact_tool_arguments(item) for item in value]
    return value


def _sensitive_argument_values(
    value: Any, *, sensitive_parent: bool = False
) -> list[str]:
    if isinstance(value, dict):
        values = []
        for key, item in value.items():
            sensitive = sensitive_parent or bool(
                re.search(
                    r"(password|secret|token|api.?key|authorization|credential)",
                    str(key),
                    re.IGNORECASE,
                )
            )
            values.extend(_sensitive_argument_values(item, sensitive_parent=sensitive))
        return values
    if isinstance(value, list):
        return [
            secret
            for item in value
            for secret in _sensitive_argument_values(
                item, sensitive_parent=sensitive_parent
            )
        ]
    if (
        sensitive_parent
        and isinstance(value, (str, int, float))
        and not isinstance(value, bool)
    ):
        secret = str(value)
        return [secret] if secret else []
    return []


def _redact_sensitive_values(text: str, arguments: Any) -> str:
    secrets = sorted(
        set(_sensitive_argument_values(arguments)),
        key=len,
        reverse=True,
    )
    for secret in secrets:
        text = text.replace(secret, "[REDACTED]")
    return text


def _tool_log_redactions(arguments: Any) -> tuple[str, ...]:
    values = _sensitive_argument_values(arguments)

    def collect_strings(value: Any) -> None:
        if isinstance(value, dict):
            for nested_value in value.values():
                collect_strings(nested_value)
        elif isinstance(value, (list, tuple)):
            for nested_value in value:
                collect_strings(nested_value)
        elif isinstance(value, str) and len(value) >= 4:
            values.append(value)

    collect_strings(arguments)
    return tuple(dict.fromkeys(values))


def _argument_value(value: Any) -> Text:
    """Render one argument value, eliding only genuinely huge payloads."""
    rendered = repr(value)
    if len(rendered) > TOOL_ARGUMENT_PREVIEW_CHARS:
        omitted = len(rendered) - TOOL_ARGUMENT_PREVIEW_CHARS
        rendered = (
            rendered[:TOOL_ARGUMENT_PREVIEW_CHARS] + f"\u2026 [{omitted} more chars]"
        )
    return Text(rendered, overflow="fold")


def _tool_request_renderable(tool_call: dict) -> Panel:
    """Build the tool-request panel: one grid row per argument."""
    name = str(tool_call.get("name") or "unknown")
    arguments = _redact_tool_arguments(tool_call.get("args", {}))
    table = Table.grid(padding=(0, 1))
    table.add_column(style=resolve_style("key"), justify="right", no_wrap=True)
    table.add_column(style=resolve_style("value"), overflow="fold")
    if isinstance(arguments, dict) and arguments:
        for key, value in arguments.items():
            table.add_row(str(key), _argument_value(value))
    else:
        table.add_row("args", _argument_value(arguments))
    return Panel(
        table,
        title=Text(f"[Tool Request] {name}", style=resolve_style("accent")),
        border_style=resolve_style("border"),
        padding=(0, 1),
    )


def _display_tool_request(tool_call: dict) -> None:
    console.print(_tool_request_renderable(tool_call))


def _display_tool_error(tool_name: str, details: str) -> None:
    console.print(
        Panel(
            Text(details),
            title=Text(
                f"\u2717 Tool '{tool_name}' returned an error",
                style=resolve_style("error"),
            ),
            border_style=resolve_style("border.error"),
        )
    )


def file_uri(value: str) -> str | None:
    """Return a ``file://`` URI for an existing file, or None if unusable.

    Only paths that resolve to a real file are linked, so arbitrary words in a
    tool result never turn into broken links.
    """
    try:
        path = Path(value).expanduser()
        if not path.is_file():
            return None
        return path.resolve().as_uri()
    except OSError, RuntimeError, ValueError:
        return None


def _append_line_with_file_links(target: Text, line: str) -> None:
    """Append one line, marking existing file paths as OSC-8 hyperlinks.

    Terminals that support hyperlinks turn the path into a clickable link;
    others print the same text unchanged, so nothing is lost either way.
    """
    position = 0
    for match in _PATH_TOKEN.finditer(line):
        candidate = match.group(1).rstrip(_TRAILING_PATH_PUNCTUATION)
        uri = file_uri(candidate) if candidate else None
        if uri is None:
            continue
        target.append(line[position : match.start(1)])
        target.append(candidate, style=f"link {uri}")
        position = match.start(1) + len(candidate)
    target.append(line[position:])


def _render_tool_result_text(result: str) -> Text | Syntax:
    """Render a tool result, colouring diff-like output when detected.

    Unified diffs are rendered with ``rich.syntax.Syntax`` so added and
    removed lines receive the diff lexer's colours.
    """
    lines = result.splitlines()
    looks_like_diff = any(
        line.startswith(("+++", "---", "@@", "+", "-")) for line in lines
    ) and any(line.startswith(("+++", "---")) for line in lines)
    if looks_like_diff:
        return Syntax(result, "diff", theme="ansi_dark", word_wrap=False)
    text = Text()
    for index, line in enumerate(lines):
        if index:
            text.append("\n")
        _append_line_with_file_links(text, line)
    return text


def _result_footer(result: str, shown: int) -> Text:
    """Return the footer line for a truncated result."""
    lines = max(len(result.splitlines()), 1)
    footer = Text(overflow="fold", style=resolve_style("muted"))
    footer.append(
        f"{lines:,} lines \u00b7 preview of {shown:,} of {len(result):,} characters \u00b7 "
    )
    footer.append("/expand", style=resolve_style("accent"))
    footer.append(" shows the full result")
    return footer


def _tool_result_panel(tool_name: str, result: str) -> Panel:
    """Build the tool-result panel, with a footer only when it was truncated."""
    preview = result[:TOOL_RESULT_PREVIEW_CHARS]
    truncated = len(result) > TOOL_RESULT_PREVIEW_CHARS
    if not preview.strip():
        preview = "(Tool completed with no textual output.)"
    body: RenderableType = _render_tool_result_text(preview)
    if truncated:
        body = Group(body, _result_footer(result, len(preview)))
    symbol = "\u2713" if not _tool_result_is_error(result) else "\u2717"
    style = resolve_style("success" if symbol == "\u2713" else "error")
    return Panel(
        body,
        title=Text(f"{symbol} Tool output: {tool_name}", style=style),
        border_style=resolve_style("border"),
    )


def _display_tool_result(tool_name: str, result: str) -> None:
    console.print(_tool_result_panel(tool_name, result))
    record_tool_result(tool_name, result)


def _tool_result_is_error(result: str) -> bool:
    return bool(
        re.search(
            r"(?im)^\s*(?:"
            r"error\b|failed\b|failure\b|could not\b|unable to\b|"
            r"(?:web search|fetch|download|execution|task|checkpoint|"
            r"final checkpoint|git [\w-]+|video processing|image processing|"
            r"camera capture|microphone recording|offline transcription)"
            r"\s+(?:failed|failure)\b"
            r")|(?:\bexit code:\s*[1-9]\b|\btraceback\b)",
            result,
        )
    )


def _local_image_input_error(
    tool_calls: list[dict],
    tool_messages: list[ToolMessage],
) -> str | None:
    """Return a local image tool result when no usable image was produced."""
    messages_by_call_id = {
        message.tool_call_id: str(message.content) for message in tool_messages
    }
    for call in tool_calls:
        if call.get("name") not in {
            "capture_webcam_image",
            "load_workspace_image",
            "load_workspace_video",
        }:
            continue
        result = messages_by_call_id.get(str(call.get("id") or ""), "")
        if "Media capture was declined" in result:
            continue
        if not re.search(r"(?:camera|workspace|video)-image:[0-9a-f]{32}", result):
            return result or "The local image tool returned no result."
    return None


def _append_captured_images_from_tool_results(
    messages: list,
    tool_messages: list[ToolMessage],
) -> None:
    for tool_message in tool_messages:
        references = re.finditer(
            r"(camera-image|workspace-image|video-image):([0-9a-f]{32})",
            str(tool_message.content),
        )
        for reference in references:
            image_message = captured_image_message(
                f"{reference.group(1)}:{reference.group(2)}"
            )
            if image_message is not None:
                messages.append(image_message)


def record_tool_result(tool_name: str, result: str) -> None:
    """Remember a full tool result so it can be expanded later (G11)."""
    with _RESULTS_LOCK:
        _RECENT_TOOL_RESULTS.append((tool_name, result))


def expand_last_tool_result(index: int = -1) -> str | None:
    """Return the full text of a stored tool result, or None if unavailable."""
    with _RESULTS_LOCK:
        if not _RECENT_TOOL_RESULTS:
            return None
        if index < 0:
            index = len(_RECENT_TOOL_RESULTS) + index
        if index < 0 or index >= len(_RECENT_TOOL_RESULTS):
            return None
        _name, result = _RECENT_TOOL_RESULTS[index]
        return result


def list_recent_tool_results() -> list[tuple[str, str]]:
    """Return (name, full_result) pairs for recently displayed tool results."""
    with _RESULTS_LOCK:
        return list(_RECENT_TOOL_RESULTS)


def display_expanded_tool_result(command: str, *, session_ui: Any = None) -> None:
    """Render the full, uncompacted output for ``/expand`` or ``/last [N]``."""
    from ui.markup import sanitize_terminal_text

    printer = (
        session_ui.print
        if session_ui is not None and hasattr(session_ui, "print")
        else console.print
    )
    parts = (command or "").split()
    if len(parts) > 1:
        try:
            result_index = int(parts[1])
        except ValueError:
            printer(
                "[warning][Last][/warning] Usage: `/last [N]` "
                "where N selects a recent tool result."
            )
            return
        expanded = expand_last_tool_result(result_index)
    else:
        expanded = expand_last_tool_result()
    if expanded is None:
        printer("[warning][Last][/warning] No tool output to expand.")
        return
    printer(Text("Full Tool Output", style=resolve_style("accent")))
    printer(Text(sanitize_terminal_text(expanded), overflow="fold"))


class _LazyProxy:
    __slots__ = ("_module", "_attr", "_value", "_loaded")

    def __init__(self, module_path, attr_name):
        self._module = module_path
        self._attr = attr_name
        self._value = None
        self._loaded = False

    def _load(self):
        if not self._loaded:
            import importlib

            module = importlib.import_module(self._module)
            self._value = getattr(module, self._attr)
            self._loaded = True
        return self._value

    def __getattr__(self, item):
        return getattr(self._load(), item)

    def __setattr__(self, name, value):
        if name in self.__slots__:
            object.__setattr__(self, name, value)
        else:
            setattr(self._load(), name, value)

    def __call__(self, *args, **kwargs):
        return self._load()(*args, **kwargs)

    def __bool__(self) -> bool:
        return bool(self._load())

    def __repr__(self):
        return repr(self._load())


captured_image_message = _LazyProxy("tools.media", "captured_image_message")
