"""Interactive directory picker with POSIX permission badges.

The picker supplies the reference view's navigation and validation without
taking over validation from the runtime: it returns a path, and the runtime's
existing sandbox checks remain authoritative.
"""

from __future__ import annotations

import contextlib
import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from rich.console import Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .console import resolve_style


@dataclass(frozen=True)
class FolderPermissionReport:
    """The access facts shown in the permission badge table."""

    path: Path
    exists: bool
    is_dir: bool
    readable: bool
    writable: bool
    executable: bool
    mode_octal: str
    error: str | None = None

    @property
    def accessible(self) -> bool:
        return (
            self.exists
            and self.is_dir
            and self.readable
            and self.writable
            and self.executable
        )

    @property
    def badge(self) -> str:
        return (
            f"{'r' if self.readable else '-'}"
            f"{'w' if self.writable else '-'}"
            f"{'x' if self.executable else '-'}"
        )


def inspect_folder(target: str | Path) -> FolderPermissionReport:
    """Inspect existence, directory type, access flags and POSIX mode."""
    path = Path(target).expanduser()
    try:
        info = path.stat()
    except OSError as exc:
        return FolderPermissionReport(
            path=path,
            exists=False,
            is_dir=False,
            readable=False,
            writable=False,
            executable=False,
            mode_octal="----",
            error=str(exc),
        )
    is_dir = stat.S_ISDIR(info.st_mode)
    return FolderPermissionReport(
        path=path,
        exists=True,
        is_dir=is_dir,
        readable=os.access(path, os.R_OK),
        writable=os.access(path, os.W_OK),
        executable=os.access(path, os.X_OK),
        mode_octal=oct(stat.S_IMODE(info.st_mode)),
        error=None if is_dir else "Target exists but is not a directory",
    )


def permission_badge_table(
    report: FolderPermissionReport,
    label: str = "Folder",
) -> Panel:
    """Render the reference's exists / directory / rwx badge matrix."""
    table = Table.grid(padding=(0, 2), expand=True)
    table.add_column(style=resolve_style("key"), width=22, no_wrap=True)
    table.add_column(style=resolve_style("value"), ratio=1)
    checks = (
        ("Path exists", report.exists, "EXISTS", "MISSING"),
        ("Directory type", report.is_dir, "DIR", "NOT DIR"),
        ("Read entries", report.readable, "READ (r)", "NO READ"),
        ("Create/modify files", report.writable, "WRITE (w)", "NO WRITE"),
        ("Enter/traverse folder", report.executable, "EXEC (x)", "NO EXEC"),
    )
    for description, ok, yes_text, no_text in checks:
        badge = Text(
            f"{'✓' if ok else '✗'} {yes_text if ok else no_text}",
            style=resolve_style("border.success" if ok else "border.error"),
        )
        table.add_row(Text(description), badge)
    table.add_row(Text("POSIX Mode"), Text(report.mode_octal))
    if report.error:
        table.add_row(Text("Note"), Text(report.error, style=resolve_style("warning")))
    overall = Text(
        "ACCESSIBLE" if report.accessible else "RESTRICTED / INACCESSIBLE",
        style=resolve_style("border.success" if report.accessible else "border.error"),
    )
    return Panel(
        Group(Text.assemble(("Permissions: ", resolve_style("muted")), overall), table),
        title=Text(f"{label} Permissions", style="bold"),
        subtitle=Text(str(report.path), style=resolve_style("muted")),
        border_style=resolve_style(
            "border.success" if report.accessible else "border.error"
        ),
        padding=(0, 1),
    )


@dataclass(frozen=True)
class DirectoryEntry:
    """One navigable row in the picker."""

    label: str
    path: Path
    badge: str = ""
    parent: bool = False


def subdirectories(current: Path, *, limit: int = 10) -> list[Path]:
    """Return visible child directories in stable name order."""
    entries: list[Path] = []
    with contextlib.suppress(OSError):
        for child in sorted(current.iterdir(), key=lambda item: item.name.lower()):
            if child.name.startswith("."):
                continue
            with contextlib.suppress(OSError):
                if child.is_dir():
                    entries.append(child)
            if len(entries) >= max(1, limit):
                break
    return entries


def picker_entries(current: Path, *, limit: int = 10) -> list[DirectoryEntry]:
    """Build the parent row and the visible child rows with rwx badges."""
    entries = [
        DirectoryEntry(".. (parent directory)", current.parent, parent=True)
    ]
    for child in subdirectories(current, limit=limit):
        report = inspect_folder(child)
        entries.append(DirectoryEntry(f"{child.name}/", child, report.badge))
    return entries


def picker_panel(
    current: Path,
    entries: list[DirectoryEntry],
    *,
    title: str,
    cursor: int = 0,
    presets: list[tuple[str, Path]] | None = None,
    allow_skip: bool = False,
) -> Panel:
    """Render the current folder, navigable entries and permission tags."""
    table = Table.grid(padding=(0, 2), expand=True)
    table.add_column(style=resolve_style("key"), width=5, no_wrap=True)
    table.add_column(style=resolve_style("value"), ratio=1)
    table.add_column(style=resolve_style("muted"), justify="right", no_wrap=True)
    if not entries:
        table.add_row("", Text("No visible subdirectories."), "")
    for index, entry in enumerate(entries, 1):
        marker = "▸" if index - 1 == cursor else " "
        table.add_row(
            Text(f"{marker}{index}"),
            Text(entry.label),
            Text(entry.badge),
        )
    report = inspect_folder(current)
    body: list[Any] = [
        Text.assemble(
            ("Current folder: ", resolve_style("muted")),
            (str(current), resolve_style("value")),
            (f"  ({report.badge})", resolve_style("muted")),
        ),
        table,
    ]
    if presets:
        body.append(
            Text(
                "Presets: "
                + " | ".join(f"{name}={path}" for name, path in presets),
                style=resolve_style("muted"),
            )
        )
    keys = "number: open · c: choose this folder · t: type path · ..: parent · q: keep current"
    if allow_skip:
        keys += " · s: skip"
    return Panel(
        Group(*body),
        title=Text(title, style="bold"),
        subtitle=Text(keys, style=resolve_style("muted")),
        border_style=resolve_style("border.info"),
        padding=(0, 1),
    )


def _ask_yes(ask: Any, question: str, *, default: bool = False) -> bool:
    try:
        answer = str(ask(f"{question} [{'Y/n' if default else 'y/N'}]: ")).strip().lower()
    except (EOFError, KeyboardInterrupt):
        return default
    if not answer:
        return default
    return answer in {"y", "yes"}


def _ensure_target(console: Any, target: Path, ask: Any) -> Path | None:
    """Validate one target, offering creation when it does not exist."""
    report = inspect_folder(target)
    if report.accessible:
        console.print(permission_badge_table(report))
        return report.path
    console.print(permission_badge_table(report))
    if not report.exists and _ask_yes(
        ask, f"Directory {target} does not exist. Create it?", default=True
    ):
        try:
            target.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            console.print(
                Text(f"Failed to create directory: {exc}", style=resolve_style("error"))
            )
            return None
        report = inspect_folder(target)
        if report.accessible:
            console.print(permission_badge_table(report))
            return report.path
    console.print(
        Text(
            "Permissions look restricted. Choose another directory or fix access.",
            style=resolve_style("warning"),
        )
    )
    return None


def pick_directory(
    console: Any,
    title: str,
    initial_path: str | Path,
    *,
    presets: list[tuple[str, Path]] | None = None,
    input_fn: Any = None,
    allow_skip: bool = False,
) -> Path | None:
    """Browse for a directory, with typed-path fallback for every entry.

    The caller decides whether this is shown at all; non-TTY sessions keep their
    existing typed prompt path and never enter this loop.
    """
    ask = input_fn if input_fn is not None else console.input
    start = Path(initial_path).expanduser()
    current = (
        start
        if start.is_dir()
        else (start.parent if start.parent.is_dir() else Path.home())
    )
    cursor = 0
    while True:
        entries = picker_entries(current)
        cursor = max(0, min(cursor, len(entries) - 1))
        console.print(
            picker_panel(
                current,
                entries,
                title=title,
                cursor=cursor,
                presets=presets,
                allow_skip=allow_skip,
            )
        )
        try:
            answer = str(
                ask(
                    "Select a number, 'c' for this folder, 't' to type a path, "
                    "'..' for parent, 'q' to keep current"
                    + (", or 's' to skip: " if allow_skip else ": ")
                )
            ).strip()
        except (EOFError, KeyboardInterrupt):
            return None
        lowered = answer.lower()
        if allow_skip and lowered in {"s", "skip"}:
            return None
        if lowered in {"q", "quit", "cancel"}:
            chosen = _ensure_target(console, current, ask)
            if chosen is not None:
                return chosen
            continue
        if lowered in {"..", "p", "parent"}:
            current = current.parent
            cursor = 0
            continue
        if lowered in {"c", "choose"}:
            chosen = _ensure_target(console, current, ask)
            if chosen is not None:
                return chosen
            continue
        if lowered in {"t", "type"}:
            try:
                typed = str(ask("Enter directory path: ")).strip()
            except (EOFError, KeyboardInterrupt):
                return None
            if not typed:
                continue
            target = Path(typed).expanduser()
            if target.is_dir():
                current = target
                cursor = 0
                continue
            chosen = _ensure_target(console, target, ask)
            if chosen is not None:
                return chosen
            continue
        if answer.isdigit():
            index = int(answer) - 1
            if 0 <= index < len(entries):
                entry = entries[index]
                if entry.parent or entry.path.is_dir():
                    current = entry.path
                    cursor = 0
                    continue
        console.print(
            Text(
                "Invalid selection. Choose a listed number or type a path.",
                style=resolve_style("warning"),
            )
        )


__all__ = [
    "DirectoryEntry",
    "FolderPermissionReport",
    "inspect_folder",
    "permission_badge_table",
    "pick_directory",
    "picker_entries",
    "picker_panel",
    "subdirectories",
]
