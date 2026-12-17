"""Runtime handling for optional libraries that are not installed.

When a feature needs an optional library that is missing, the application asks
the user whether to install it now. The user can confirm the install or omit the
command for now; nothing is installed without confirmation.
"""

from __future__ import annotations

import importlib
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


def _resolve_console(console: Any) -> Any:
    if console is not None:
        return console
    from ui.console import console as shared_console

    return shared_console


def _confirm_install(library: str, console: Any) -> bool:
    try:
        interactive = bool(sys.stdin.isatty())
    except AttributeError, ValueError, OSError:
        interactive = False
    if not interactive:
        return False
    try:
        answer = console.input(
            f"Library '{library}' is not installed. "
            f"Install '{package_name_for(library)}' now? [y/N] "
        )
    except EOFError, KeyboardInterrupt:
        return False
    return str(answer or "").strip().lower() in {"y", "yes"}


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
    return result.returncode == 0 and is_library_available(library)


def handle_missing_library(
    library: str,
    *,
    console: Any = None,
    command: str | None = None,
) -> bool:
    """Ask to install a missing library or omit the command.

    Returns True when the library is available (already or after install),
    False when the user omits the command.
    """
    if is_library_available(library):
        return True
    console = _resolve_console(console)
    if command:
        console.print(f"Command '{command}' needs library '{library}'.")
    if not _confirm_install(library, console):
        return False
    return install_library(library)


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
    "is_library_available",
]
