"""The single shared rich console used by the CLI runtime and its helpers."""

from __future__ import annotations

import contextlib
from contextlib import nullcontext
from typing import Any

from rich.console import Console
from rich.style import Style

from .theme import MESSAGE_SYMBOLS, build_theme, fallback_style


class ThemedConsole(Console):
    """A shared console that also exposes one method per message level."""

    def print(self, *args: Any, **kwargs: Any) -> None:
        """Render through the live chat transcript while it owns the terminal."""
        from .chat_screen import capture_console_print

        if capture_console_print(self, *args, **kwargs):
            return
        super().print(*args, **kwargs)

    def input(self, *args: Any, **kwargs: Any) -> str:
        """Prompt for input without hiding the prompt under live regions.

        Rich renders ``Console.input`` through the active ``Live`` region, so a
        prompt issued mid-turn is painted into the footer and scrolls away. Stop
        the chat screen and footer for the duration of the prompt and repaint
        them afterwards so the cursor and the question are always visible.
        """
        from .chat_screen import active_chat_screen
        from .status_bar import get_active_footer

        screen = active_chat_screen()
        footer = get_active_footer(self)
        footer_started = footer is not None and bool(getattr(footer, "started", False))
        with screen.console_prompt() if screen is not None else nullcontext():
            if footer_started and footer is not None:
                footer.stop()
            try:
                answer = super().input(*args, **kwargs)
            finally:
                if footer_started and footer is not None:
                    footer.start()
        if screen is not None and args and isinstance(args[0], str):
            # The question was printed on the real terminal while the
            # alternate screen was paused.  Keep it in the transcript so the
            # answer's context does not vanish when the screen resumes.
            from .chat_screen import _console_arg_to_renderable

            screen.append(_console_arg_to_renderable(args[0], kwargs))
        return answer

    def _print_level(self, level: str, *args: Any, **kwargs: Any) -> None:
        symbol = MESSAGE_SYMBOLS.get(level, "")
        style = level
        prefix = f"[{style}]{symbol}[/] " if symbol else ""
        self.print(f"{prefix}", end="", markup=True)
        self.print(*args, **kwargs)

    def info(self, *args: Any, **kwargs: Any) -> None:
        self._print_level("info", *args, **kwargs)

    def success(self, *args: Any, **kwargs: Any) -> None:
        self._print_level("success", *args, **kwargs)

    def warning(self, *args: Any, **kwargs: Any) -> None:
        self._print_level("warning", *args, **kwargs)

    def error(self, *args: Any, **kwargs: Any) -> None:
        self._print_level("error", *args, **kwargs)


def build_console(light: bool | None = None) -> ThemedConsole:
    """Return a console with the named theme for the requested palette.

    A named theme provides one style per message level and every semantic
    colour used by rich renderables. Rich still honours ``NO_COLOR`` and
    terminal capability detection. ``light`` overrides ``PRIVATE_AGENT_LIGHT``.
    """

    return ThemedConsole(theme=build_theme(light))


def resolve_style(name: str) -> Style:
    """Resolve a semantic style name against the shared theme.

    Returns a concrete ``Style`` so a renderable still works on a console that
    does not carry the application theme (tests, embedded tools).
    """
    return console.get_style(name, default=fallback_style(name))


def apply_theme(light: bool | None = None) -> None:
    """Re-theme the shared console in place (used after ``--light`` is parsed).

    The console object is imported all over the application, so the palette is
    pushed onto it rather than rebuilt.
    """

    console.push_theme(build_theme(light))


@contextlib.contextmanager
def console_to_stderr(enabled: bool = True):
    """Send shared console output to stderr for machine-readable runs.

    Headless JSON mode reserves stdout for one versioned JSON object per
    line. Human startup, tool and ribbon output goes to stderr instead, and
    the previous stream is restored when the run ends.
    """
    previous = console.stderr
    if enabled:
        console.stderr = True
    try:
        yield
    finally:
        console.stderr = previous


def _level_function(level: str):
    def printer(*args: Any, console: Any = None, **kwargs: Any) -> None:
        target = console if console is not None else console_global
        target._print_level(level, *args, **kwargs)

    return printer


def console_size(console: Any) -> tuple[int, int]:
    """Return ``(width, height)`` for *console*, tolerating a tuple size.

    Some consoles (and test doubles) expose ``size`` as a plain ``(w, h)``
    tuple rather than a Rich ``ConsoleDimensions`` object, so every caller
    goes through here instead of touching ``.width``/``.height`` directly.
    """
    size = getattr(console, "size", None)
    if isinstance(size, tuple):
        width = size[0] if len(size) > 0 else None
        height = size[1] if len(size) > 1 else None
    elif size is not None:
        width = getattr(size, "width", None)
        height = getattr(size, "height", None)
    else:
        width = getattr(console, "width", None)
        height = getattr(console, "height", None)
    if width is None or height is None:
        try:
            import shutil

            terminal = shutil.get_terminal_size()
            width = getattr(terminal, "columns", None)
            height = getattr(terminal, "lines", None)
        except OSError, ValueError:
            width = None
            height = None
    try:
        return int(width or 80), int(height or 25)
    except TypeError, ValueError:
        return 80, 25


console = build_console()
console_global = console

__all__ = [
    "ThemedConsole",
    "apply_theme",
    "build_console",
    "console",
    "console_to_stderr",
    "console_global",
    "error",
    "info",
    "print_error",
    "print_info",
    "print_success",
    "print_warning",
    "resolve_style",
    "confirm_prompt_text",
    "parse_confirm_answer",
    "success",
    "warning",
]

info = _level_function("info")
success = _level_function("success")
warning = _level_function("warning")
error = _level_function("error")

# Backwards/alternate friendly aliases.
print_info = info
print_success = success
print_warning = warning
print_error = error


def confirm_prompt_text(
    question: str,
    *,
    default: bool = False,
    level: str = "warning",
) -> str:
    """Format a uniform runtime confirmation prompt across all modules."""
    hint = "Y/n" if default else "y/N"
    tag = level if level in {"info", "warning", "error", "success"} else "warning"
    clean = str(question).strip().rstrip(":")
    return f"[{tag}]{clean} \\[{hint}]: [/{tag}]"


def parse_confirm_answer(answer: str | None, *, default: bool = False) -> bool:
    """Parse a y/n confirmation answer, falling back to ``default`` on empty input."""
    cleaned = str(answer or "").strip().lower()
    if not cleaned:
        return bool(default)
    if cleaned in {"y", "yes"}:
        return True
    if cleaned in {"n", "no"}:
        return False
    return bool(default)
