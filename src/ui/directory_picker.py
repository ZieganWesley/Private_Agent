"""Interactive directory picker with POSIX permission badges matching PROD_UI."""

from __future__ import annotations

import contextlib
import os
import stat
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from rich.console import Group
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .console import resolve_style
from .states import empty_state, error_state
from .power_profile import POWER_MANAGER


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
    """Render the reference's Check / Status rwx badge matrix."""
    table = Table(
        show_header=True,
        header_style=resolve_style("accent"),
        box=None,
        padding=(0, 2),
        expand=True,
    )
    table.add_column("Check", style=resolve_style("key"), width=22, no_wrap=True)
    table.add_column("Status", style=resolve_style("value"), ratio=1)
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
        table,
        title=Text.assemble(
            (f"{label} Permissions", "bold"),
            (" · ", resolve_style("muted")),
            overall,
        ),
        subtitle=Text(str(report.path), style=resolve_style("muted")),
        border_style=resolve_style(
            "border.success" if report.accessible else "border.error"
        ),
        padding=(0, 1),
        expand=True,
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
        DirectoryEntry(".. (parent directory)", current.parent, badge="up", parent=True)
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
    tty_keys: bool = False,
) -> Panel:
    """Render the current folder, navigable entries and permission tags."""
    table = Table(show_header=False, box=None, padding=(0, 2), expand=True)
    table.add_column("Key", style=resolve_style("key"), width=5, no_wrap=True)
    table.add_column("Entry", style=resolve_style("value"), ratio=1)
    table.add_column(
        "Access", style=resolve_style("border.success"), justify="right", no_wrap=True
    )
    for index, entry in enumerate(entries, 1):
        selected = index - 1 == cursor
        ptr = "›" if (tty_keys and selected) else ("▸" if selected else " ")
        key_text = ptr if tty_keys else f"{ptr}{index}"
        label_style = "bold" if selected else resolve_style("value")
        table.add_row(
            Text(
                key_text,
                style=resolve_style("accent") if selected else resolve_style("key"),
            ),
            Text(entry.label, style=label_style),
            Text(entry.badge),
        )
    report = inspect_folder(current)
    status_style = resolve_style(
        "border.success" if report.accessible else "border.error"
    )
    status_label = (
        "rwx ok"
        if report.accessible
        else f"r:{int(report.readable)} w:{int(report.writable)} x:{int(report.executable)}"
    )
    body: list[Any] = [
        Text.assemble(
            ("Current folder: ", resolve_style("muted")),
            (str(current), resolve_style("accent")),
            ("  (", resolve_style("muted")),
            (status_label, status_style),
            (")", resolve_style("muted")),
        ),
        (empty_state("No visible subdirectories.") if not entries else table),
    ]
    if presets:
        body.append(
            Text(
                "Presets: " + " | ".join(f"{name}={path}" for name, path in presets),
                style=resolve_style("muted"),
            )
        )
    if tty_keys:
        keys = "↑/↓ move · Enter open dir · c use dir · t type path · q keep default"
    else:
        keys = "number: open · c: choose this folder · t: type path · ..: parent · q: keep current"
    if allow_skip:
        keys += " · s: skip"
    return Panel(
        Group(*body),
        title=Text(title, style="bold"),
        subtitle=Text(keys, style=resolve_style("muted")),
        border_style=resolve_style("border"),
        padding=(0, 1),
        expand=True,
    )


def _ask_yes(ask: Any, question: str, *, default: bool = False) -> bool:
    try:
        answer = (
            str(ask(f"{question} [{'Y/n' if default else 'y/N'}]: ")).strip().lower()
        )
    except EOFError:
        return default
    if not answer:
        return default
    return answer in {"y", "yes"}


def _ensure_target(
    console: Any, target: Path, ask: Any, label: str = "Folder"
) -> Path | None:
    """Validate one target, offering creation when it does not exist."""
    report = inspect_folder(target)
    if report.accessible:
        console.print(permission_badge_table(report, label=label))
        return report.path
    if not report.exists and _ask_yes(
        ask, f"Directory {target} does not exist. Create it?", default=True
    ):
        try:
            target.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            console.print(
                error_state(
                    f"Failed to create directory: {exc}",
                    title="Error",
                )
            )
            return None
        report = inspect_folder(target)
        if report.accessible:
            console.print(permission_badge_table(report, label=label))
            return report.path
    console.print(permission_badge_table(report, label=label))
    console.print(
        Text(
            "Permissions look restricted. Choose another directory or fix access.",
            style=resolve_style("warning"),
        )
    )
    return None


@contextlib.contextmanager
def _raw_tty() -> Iterator[int | None]:
    if not sys.stdin.isatty():
        yield None
        return
    import termios
    import tty

    fd = sys.stdin.fileno()
    old_attrs = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        yield fd
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old_attrs)


def _read_escape(fd: int) -> str:
    first = os.read(fd, 1).decode("utf-8", errors="ignore")
    if first != "[":
        return first
    seq = ["["]
    while len(seq) < 12:
        nxt = os.read(fd, 1).decode("utf-8", errors="ignore")
        if not nxt:
            break
        seq.append(nxt)
        if nxt == "~" or nxt.isalpha():
            break
    return "".join(seq)


def _read_key() -> str:
    with _raw_tty() as fd:
        if fd is None:
            line = sys.stdin.readline()
            if not line:
                raise EOFError
            return "\r"
        ch = os.read(fd, 1).decode("utf-8", errors="ignore")
        if ch == "\x1b":
            return "\x1b" + _read_escape(fd)
        return ch


def _pick_directory_live(
    console: Any,
    title: str,
    start: Path,
    *,
    presets: list[tuple[str, Path]] | None = None,
    allow_skip: bool = False,
) -> Path | None:
    """Interactive Live arrow-key directory browser matching PROD_UI."""
    current = (
        start
        if start.is_dir()
        else (start.parent if start.parent.is_dir() else Path.home())
    )
    cursor = 0

    def _limit() -> int:
        height = getattr(getattr(console, "size", None), "height", 24) or 24
        return max(4, int(height) - 13)

    def _render() -> Panel:
        entries = picker_entries(current, limit=_limit())
        clamped = max(0, min(cursor, max(0, len(entries) - 1)))
        return picker_panel(
            current,
            entries,
            title=title,
            cursor=clamped,
            presets=presets,
            allow_skip=allow_skip,
            tty_keys=True,
        )

    with contextlib.suppress(AttributeError, OSError, ValueError):
        console.clear()
    POWER_MANAGER.set_module_active("picker", True)
    try:
        with Live(
            _render(), console=console, auto_refresh=False, transient=True
        ) as live:
            while True:
                entries = picker_entries(current, limit=_limit())
                cursor = max(0, min(cursor, max(0, len(entries) - 1)))
                live.update(_render(), refresh=True)

                key = _read_key()
                POWER_MANAGER.mark_activity("picker")
                if key in ("\x1b[A", "k") and entries:
                    cursor = (cursor - 1) % len(entries)
                elif key in ("\x1b[B", "j") and entries:
                    cursor = (cursor + 1) % len(entries)
                elif key in ("\r", "\n") and entries:
                    target = entries[cursor].path
                    if target.is_dir():
                        current = target.resolve()
                        cursor = 0
                elif key.lower() == "c":
                    break
                elif key.lower() == "q":
                    current = start
                    break
                elif allow_skip and key.lower() == "s":
                    return None
                elif key.lower() == "t":
                    live.stop()
                    typed = console.input("Enter directory path: ").strip()
                    if typed:
                        current = Path(typed).expanduser()
                    cursor = 0
                    with contextlib.suppress(AttributeError, OSError, ValueError):
                        console.clear()
                    live.start()
                elif key == "\x03":
                    raise KeyboardInterrupt
    finally:
        POWER_MANAGER.set_module_active("picker", False)

    with contextlib.suppress(AttributeError, OSError, ValueError):
        console.clear()
    chosen = _ensure_target(console, current, console.input, label=title)
    if chosen is not None:
        return chosen
    if _ask_yes(console.input, "Enter a different path?", default=False):
        return _pick_directory_live(
            console, title, Path.home(), presets=presets, allow_skip=allow_skip
        )
    return current


def pick_directory(
    console: Any,
    title: str,
    initial_path: str | Path,
    *,
    presets: list[tuple[str, Path]] | None = None,
    input_fn: Any = None,
    allow_skip: bool = False,
) -> Path | None:
    """Browse for a directory (Live arrow-key UI on a TTY, numbered fallback otherwise)."""
    start = Path(initial_path).expanduser()
    if (
        input_fn is None
        and getattr(console, "is_terminal", False)
        and sys.stdin.isatty()
        and sys.stdout.isatty()
    ):
        return _pick_directory_live(
            console, title, start, presets=presets, allow_skip=allow_skip
        )

    ask = input_fn if input_fn is not None else console.input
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
        except EOFError:
            return None
        lowered = answer.lower()
        if allow_skip and lowered in {"s", "skip"}:
            return None
        if lowered in {"q", "quit", "cancel"}:
            chosen = _ensure_target(console, current, ask, label=title)
            if chosen is not None:
                return chosen
            continue
        if lowered in {"..", "p", "parent"}:
            current = current.parent
            cursor = 0
            continue
        if lowered in {"c", "choose"}:
            chosen = _ensure_target(console, current, ask, label=title)
            if chosen is not None:
                return chosen
            continue
        if lowered in {"t", "type"}:
            try:
                typed = str(ask("Enter directory path: ")).strip()
            except EOFError:
                return None
            if not typed:
                continue
            target = Path(typed).expanduser()
            if target.is_dir():
                current = target
                cursor = 0
                continue
            chosen = _ensure_target(console, target, ask, label=title)
            if chosen is not None:
                return chosen
            continue
        if answer.isascii() and answer.isdigit():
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
