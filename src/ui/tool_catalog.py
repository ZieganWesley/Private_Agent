"""Rich rendering for the tool catalogue used by ``/list_tools``."""

from __future__ import annotations

from typing import Any

from rich.table import Table

from .console import console as _shared_console


def print_tool_catalog(
    entries: Any,
    *,
    unavailable_names: Any = frozenset(),
    override_tool_list: Any = frozenset(),
    console: Any = None,
) -> None:
    """Print available, unavailable and overridden tools in one table."""
    target = console if console is not None else _shared_console
    unavailable_names = set(unavailable_names)
    override_tool_list = set(override_tool_list)
    overridden_unavailable = unavailable_names & override_tool_list
    available_count = len(entries) - len(
        unavailable_names & {entry["name"] for entry in entries}
    )
    overridden_count = len(
        overridden_unavailable & {entry["name"] for entry in entries}
    )
    table = Table(
        title=(
            f"Tool Catalog ({available_count} available, "
            f"{len(entries) - available_count} unavailable, "
            f"{overridden_count} overridden)"
        ),
        box=None,
        expand=True,
        padding=(0, 1),
        show_lines=False,
    )
    table.add_column(
        "Tool / source",
        style="bold cyan",
        no_wrap=True,
        overflow="ellipsis",
    )
    table.add_column(
        "Description",
        ratio=3,
        no_wrap=True,
        overflow="ellipsis",
    )
    table.add_column(
        "Permission / effects",
        ratio=2,
        style="yellow",
        no_wrap=True,
        overflow="ellipsis",
    )
    for entry in entries:
        description = " ".join(entry["description"].split()) or "No description"
        access = f"{entry['permission']}; {entry['effects']}"
        unavailable = entry["name"] in unavailable_names
        overridden = entry["name"] in overridden_unavailable
        tool_label = f"{entry['name']} ({entry['origin']})"
        if overridden:
            tool_label += " (override)"
        table.add_row(
            tool_label,
            description,
            access,
            style=("red strike" if overridden else "strike") if unavailable else None,
        )
    target.print(table)


__all__ = ["print_tool_catalog"]
