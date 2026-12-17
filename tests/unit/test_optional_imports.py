"""Regression guards for optional RAG and media extras.

Core startup must stay light: importing the agent, its runtime or the tool
package must not pull in the heavy optional dependencies (OpenCV, NumPy,
Pillow, sounddevice, Whisper, chromadb, ...). Those are imported lazily,
inside the tool that needs them, so a missing extra never breaks startup and
the core import budget is unaffected.
"""

from __future__ import annotations

import json
import subprocess
import sys
from types import SimpleNamespace

HEAVY_OPTIONAL_MODULES = (
    "cv2",
    "numpy",
    "PIL",
    "sounddevice",
    "faster_whisper",
    "whisper",
    "chromadb",
    "langchain_chroma",
    "langchain_community",
    "pydub",
)


def _heavy_modules_present(import_statement: str) -> list[str]:
    code = (
        f"{import_statement}\n"
        "import json, sys\n"
        f"heavy = {list(HEAVY_OPTIONAL_MODULES)!r}\n"
        "present = [name for name in heavy if name in sys.modules]\n"
        "print(json.dumps(present))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    assert lines, result.stderr
    return json.loads(lines[-1])


def test_core_import_does_not_pull_optional_rag_or_media_extras() -> None:
    present = _heavy_modules_present("import cli, agent.runtime, config")
    assert present == [], f"core import pulled optional extras: {present}"


def test_tools_package_does_not_pull_optional_rag_or_media_extras() -> None:
    present = _heavy_modules_present("import tools")
    assert present == [], f"tools package pulled optional extras: {present}"


def test_rag_package_does_not_pull_optional_rag_extras() -> None:
    present = _heavy_modules_present("import rag")
    assert present == [], f"rag package pulled optional extras: {present}"


def test_media_module_does_not_pull_optional_media_extras() -> None:
    present = _heavy_modules_present("import tools.media")
    assert present == [], f"tools.media pulled optional extras: {present}"


class _FakeConsole:
    def __init__(self, answer: str) -> None:
        self.answer = answer
        self.output: list[str] = []
        self.prompts: list[str] = []

    def print(self, text: str) -> None:
        self.output.append(text)

    def input(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.answer


def test_missing_library_prompt_can_omit_command(monkeypatch) -> None:
    import utils.optional_dependencies as deps

    console = _FakeConsole("n")
    installs: list[str] = []
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr(deps, "is_library_available", lambda _name: False)
    monkeypatch.setattr(
        deps, "install_library", lambda name: installs.append(name) or True
    )

    result = deps.handle_missing_library(
        "cv2", console=console, command="capture_webcam_image"
    )

    assert result is False
    assert console.output == ["Command 'capture_webcam_image' needs library 'cv2'."]
    assert "Install 'opencv-python-headless' now? [y/N]" in console.prompts[0]
    assert installs == []


def test_missing_library_prompt_installs_after_confirmation(monkeypatch) -> None:
    import utils.optional_dependencies as deps

    console = _FakeConsole("y")
    installs: list[str] = []
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr(deps, "is_library_available", lambda _name: False)
    monkeypatch.setattr(
        deps, "install_library", lambda name: installs.append(name) or True
    )

    result = deps.handle_missing_library(
        "cv2", console=console, command="capture_webcam_image"
    )

    assert result is True
    assert installs == ["cv2"]
