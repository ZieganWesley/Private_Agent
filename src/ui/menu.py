"""Rich menu rendering and numbered selection matching PROD_UI.select_menu_option."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from rich.markup import escape
from rich.console import Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .console import resolve_style
from .states import empty_state


@dataclass(frozen=True)
class MenuOption:
    """One menu row: the value returned, its label, and an optional hint."""

    value: str
    label: str
    hint: str = ""


def _entries(options: Sequence[Any]) -> tuple[MenuOption, ...]:
    entries: list[MenuOption] = []
    for option in options:
        if isinstance(option, MenuOption):
            entries.append(option)
        elif len(option) == 2:
            entries.append(MenuOption(str(option[0]), str(option[1])))
        else:
            entries.append(MenuOption(str(option[0]), str(option[1]), str(option[2])))
    return tuple(entries)


def menu_panel(
    title: str,
    options: Sequence[Any],
    *,
    subtitle: str | None = None,
    default: str | None = None,
) -> Any:
    """Render ``options`` as a full-width, numbered Rich table inside a Panel."""
    entries = _entries(options)
    table = Table(show_header=False, box=None, padding=(0, 0), expand=True)
    table.add_column("Row", no_wrap=True)

    if entries:
        for index, entry in enumerate(entries, 1):
            is_default = default is not None and entry.value == default
            label_style = "bold" if is_default else resolve_style("value")
            line = Text()
            line.append(f"[{index}] ", style=resolve_style("key"))
            line.append(entry.label, style=label_style)
            if entry.hint:
                line.append("  " + entry.hint, style=resolve_style("muted"))
            table.add_row(line)

    if not entries:
        content = Group(empty_state("No options."))
    else:
        content = table
    return Panel(
        content,
        title=Text(title, style="bold"),
        subtitle=Text(subtitle, style=resolve_style("muted")) if subtitle else None,
        border_style=resolve_style("border"),
        padding=(0, 1),
        expand=True,
    )


def select_menu(
    title: str,
    options: Sequence[Any],
    *,
    console: Any,
    input_fn: Any = None,
    default: str | None = None,
    prompt: str = "Select option",
    subtitle: str | None = None,
    allow_custom: bool = False,
    allow_cancel: bool = False,
) -> str | None:
    """Show a full-width Rich menu and return the chosen option value.

    ``options`` accepts ``MenuOption`` or ``(value, label[, hint])`` tuples.
    A number selects by position; an exact value also works for text menus.
    ``allow_custom`` returns an unrecognised answer unchanged. Invalid answers
    return ``default``.
    """
    entries = _entries(options)
    if not entries:
        return None
    console.print("")
    console.print(menu_panel(title, options, subtitle=subtitle, default=default))
    choose = input_fn if input_fn is not None else console.input
    values = [entry.value for entry in entries]
    default_display = str(values.index(default) + 1) if default in values else default
    message = f"{prompt} [1-{len(entries)}]"
    if default_display:
        message += f" (Default: {escape(str(default_display))})"
    try:
        answer = str(choose(f"[info]{message}: [/info]")).strip()
    except EOFError:
        # Ctrl+C is a request to stop configuring, so it is not turned into a
        # default answer here; it propagates to the CLI's interrupt handler.
        return None
    if not answer:
        return default
    if allow_cancel and answer.lower() in {"q", "quit", "cancel", "exit", "esc"}:
        return None
    if answer in values:
        return answer
    if answer.isascii() and answer.isdigit() and 1 <= int(answer) <= len(entries):
        return entries[int(answer) - 1].value
    if allow_custom:
        return answer
    console.print(f"[warning][Menu][/warning] Invalid choice: {answer}")
    return default


__all__ = ["MenuOption", "menu_panel", "select_menu"]
