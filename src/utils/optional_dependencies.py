"""Runtime handling for optional libraries that are not installed.

When a feature needs an optional library that is missing, the application asks
the user whether to install it now. The user can confirm the install or omit the
command for now; nothing is installed without confirmation. In a standalone
binary that cannot run pip, the user gets the exact manual install command and
can confirm back to re-check availability.
"""

from __future__ import annotations

import importlib
import shlex
import shutil
import subprocess
import sys
from types import ModuleType
from typing import Any

PACKAGE_BY_MODULE = {
    "cv2": "opencv-python-headless",
    "PIL": "Pillow",
    "sounddevice": "sounddevice",
    "faster_whisper": "faster-whisper",
    "langchain_chroma": "langchain-chroma",
    "pypdf": "pypdf",
    "rank_bm25": "rank-bm25",
    "langchain_ollama": "langchain-ollama",
    "ollama": "ollama",
    "tree_sitter": "tree-sitter",
}


def package_name_for(library: str) -> str:
    """Return the pip package name for a module name."""
    return PACKAGE_BY_MODULE.get(library, library)


def is_library_available(library: str) -> bool:
    """Return whether an optional library can be imported."""
    try:
        importlib.import_module(library)
    except Exception:  # noqa: BLE001 - import probe
        return False
    return True


def is_frozen_runtime() -> bool:
    """Return whether this process runs from a standalone binary."""
    return bool(getattr(sys, "frozen", False))


def _runtime_label() -> str:
    """Return the detected platform and runtime kind for install guidance."""
    from platform_support import detect_platform

    info = detect_platform()
    platform_text = f"{info.name} ({info.machine})" if info.machine else info.name
    kind = "standalone binary" if is_frozen_runtime() else "Python environment"
    return f"{kind} on {platform_text}"


def _python_command() -> str:
    """Return the Python executable to show in a manual install command."""
    if not is_frozen_runtime():
        return sys.executable or "python3"
    for candidate in ("python3", "python"):
        path = shutil.which(candidate)
        if path:
            return path
    return "python3"


def manual_install_command(library: str) -> str:
    """Return the exact pip install command for a missing library."""
    package = package_name_for(library)
    return f"{shlex.quote(_python_command())} -m pip install {shlex.quote(package)}"


def _resolve_console(console: Any) -> Any:
    if console is not None:
        return console
    from ui.console import console as shared_console

    return shared_console


def _is_interactive() -> bool:
    try:
        return bool(sys.stdin.isatty())
    except AttributeError, ValueError, OSError:
        return False


def _ask(console: Any, prompt: str) -> str | None:
    if not _is_interactive():
        return None
    try:
        return str(console.input(prompt) or "")
    except EOFError, KeyboardInterrupt:
        return None


def _omit_message(library: str, command: str | None, *, still_missing: bool) -> str:
    state = "is still not installed" if still_missing else "is not installed"
    if command:
        return f"Command '{command}' omitted: library '{library}' {state}."
    return f"Action omitted: library '{library}' {state}."


def install_library(library: str) -> bool:
    """Install a library with pip after the user has confirmed it."""
    try:
        result = subprocess.run(
            [sys.executable, "-m", "pip", "install", package_name_for(library)],
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        return False
    importlib.invalidate_caches()
    return result.returncode == 0 and is_library_available(library)


def _manual_install_message(library: str) -> str:
    package = package_name_for(library)
    command = manual_install_command(library)
    if is_frozen_runtime():
        reason = "cannot run pip automatically"
    else:
        reason = "could not complete the automatic install"
    return (
        f"The {_runtime_label()} {reason}. "
        f"Install package '{package}' manually with: {command}"
    )


def _confirm_after_manual_install(
    library: str,
    *,
    console: Any,
    command: str | None,
) -> bool:
    answer = _ask(
        console,
        "Press Enter after installing to check again, or type 'n' to omit: ",
    )
    if answer is None or answer.strip().lower() in {"n", "no"}:
        console.print(_omit_message(library, command, still_missing=False))
        return False
    importlib.invalidate_caches()
    if is_library_available(library):
        console.print(f"Library '{library}' is now available.")
        return True
    console.print(_omit_message(library, command, still_missing=True))
    return False


def handle_missing_library(
    library: str,
    *,
    console: Any = None,
    command: str | None = None,
) -> bool:
    """Ask to install a missing library or omit the command.

    Returns True when the library is available (already, after automatic
    install, or after a manual install confirmed by the user), False when the
    user omits the command or the library is still missing.
    """
    if is_library_available(library):
        return True
    console = _resolve_console(console)
    if command:
        console.print(f"Command '{command}' needs library '{library}'.")
    if not _is_interactive():
        return False
    answer = _ask(
        console,
        f"Library '{library}' is not installed. "
        f"Install '{package_name_for(library)}' now? [y/N] ",
    )
    if answer is None or answer.strip().lower() not in {"y", "yes"}:
        console.print(_omit_message(library, command, still_missing=False))
        return False
    if not is_frozen_runtime() and install_library(library):
        return True
    console.print(_manual_install_message(library))
    return _confirm_after_manual_install(library, console=console, command=command)


def import_optional_library(
    library: str,
    *,
    console: Any = None,
    command: str | None = None,
) -> ModuleType | None:
    """Import a library, asking to install it first when it is missing."""
    try:
        return importlib.import_module(library)
    except ImportError:
        if not handle_missing_library(library, console=console, command=command):
            return None
        try:
            return importlib.import_module(library)
        except ImportError:
            return None


__all__ = [
    "handle_missing_library",
    "import_optional_library",
    "install_library",
    "is_frozen_runtime",
    "is_library_available",
    "manual_install_command",
]
