"""Runtime handling for optional libraries that are not installed.

When a feature needs an optional library that is missing, the application asks
the user whether to install it now. The user can confirm the install or omit the
command for now; nothing is installed without confirmation.
"""

from __future__ import annotations

import importlib
import subprocess
import sys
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
    "psutil": "psutil",
    "pyfiglet": "pyfiglet",
}


def module_name_for(library: str) -> str:
    """Normalize a library name to its importable module name."""
    name = str(library or "").strip()
    aliases = {
        "opencv": "cv2",
        "pillow": "PIL",
        "whisper": "faster_whisper",
        "chroma": "langchain_chroma",
        "bm25": "rank_bm25",
    }
    return aliases.get(name.lower(), name)


def package_name_for(library: str) -> str:
    """Return the pip package name for a module/library name."""
    module = module_name_for(library)
    return PACKAGE_BY_MODULE.get(module, module)


def is_library_available(library: str) -> bool:
    """Return whether an optional library can be imported."""
    module = module_name_for(library)
    try:
        importlib.import_module(module)
    except Exception:  # noqa: BLE001 - import probe
        return False
    return True


def missing_library_message(library: str) -> str:
    """Return a short message explaining that a library is missing."""
    module = module_name_for(library)
    package = package_name_for(library)
    return (
        f"Library '{module}' is not installed. "
        f"Install it with: python -m pip install '{package}'."
    )


def prompt_install_library(
    library: str,
    *,
    console: Any = None,
    default: bool = False,
) -> bool:
    """Ask the user whether to install a missing library now."""
    if console is None:
        from ui.console import console as shared_console

        console = shared_console
    try:
        interactive = bool(sys.stdin.isatty())
    except AttributeError, ValueError, OSError:
        interactive = False
    if not interactive and not getattr(console, "_force_prompt", False):
        return False
    module = module_name_for(library)
    package = package_name_for(library)
    try:
        answer = console.input(
            f"Library '{module}' is not installed. Install '{package}' now? [Y/n] "
            if default
            else f"Library '{module}' is not installed. Install '{package}' now? [y/N] "
        )
    except EOFError, KeyboardInterrupt:
        return False
    cleaned = str(answer or "").strip().lower()
    if not cleaned:
        return bool(default)
    return cleaned in {"y", "yes"}


def install_library(library: str) -> bool:
    """Install a library with pip after the user has confirmed it."""
    package = package_name_for(library)
    try:
        result = subprocess.run(
            [sys.executable, "-m", "pip", "install", package],
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        return False
    if result.returncode != 0:
        return False
    module = module_name_for(library)
    try:
        importlib.import_module(module)
    except Exception:  # noqa: BLE001 - import probe
        return False
    return True


def ensure_optional_dependency(
    library: str,
    *,
    console: Any = None,
    default: bool = False,
    install: bool = True,
) -> bool:
    """Ensure a library is available, prompting to install it if missing."""
    if is_library_available(library):
        return True
    if not prompt_install_library(library, console=console, default=default):
        return False
    if not install:
        return is_library_available(library)
    return install_library(library)


async def ensure_optional_dependency_async(
    library: str,
    *,
    console: Any = None,
    default: bool = False,
    install: bool = True,
) -> bool:
    """Async version of ensure_optional_dependency."""
    import asyncio

    if is_library_available(library):
        return True
    if not prompt_install_library(library, console=console, default=default):
        return False
    if not install:
        return is_library_available(library)
    return await asyncio.to_thread(install_library, library)


def handle_missing_library(
    library: str,
    *,
    console: Any = None,
    default: bool = False,
    command: str | None = None,
) -> bool:
    """Ask to install a missing library or omit the command.

    Returns True when the library is available (already or after install),
    False when the user omits the command.
    """
    if is_library_available(library):
        return True
    if command:
        try:
            if console is None:
                from ui.console import console as shared_console

                console = shared_console
            console.print(
                f"Command '{command}' needs library '{module_name_for(library)}'."
            )
        except Exception:  # noqa: BLE001 - best effort
            pass
    if not prompt_install_library(library, console=console, default=default):
        return False
    return install_library(library)


# Backwards/alternative names.
optional_dependency_available = is_library_available
library_available = is_library_available
missing_library = missing_library_message
prompt_to_install = prompt_install_library
confirm_install_or_omit = handle_missing_library
resolve_missing_library = handle_missing_library
install_or_omit = handle_missing_library
ensure_library = ensure_optional_dependency
ensure_library_async = ensure_optional_dependency_async


__all__ = [
    "PACKAGE_BY_MODULE",
    "ensure_library",
    "ensure_library_async",
    "ensure_optional_dependency",
    "ensure_optional_dependency_async",
    "handle_missing_library",
    "install_library",
    "is_library_available",
    "library_available",
    "missing_library",
    "missing_library_message",
    "module_name_for",
    "optional_dependency_available",
    "package_name_for",
    "prompt_install_library",
    "prompt_to_install",
]
