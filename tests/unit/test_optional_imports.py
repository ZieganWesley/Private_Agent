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
    def __init__(self, answers: str | list[str]) -> None:
        self.answers = [answers] if isinstance(answers, str) else list(answers)
        self.output: list[str] = []
        self.prompts: list[str] = []

    def print(self, text: str, **_kwargs) -> None:
        self.output.append(text)

    def input(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.answers.pop(0) if self.answers else ""


def _standalone(monkeypatch) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))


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
    assert console.output == [
        "Command 'capture_webcam_image' needs library 'cv2'.",
        "Command 'capture_webcam_image' omitted: library 'cv2' is not installed.",
    ]
    assert len(console.prompts) == 1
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
    assert console.output == ["Command 'capture_webcam_image' needs library 'cv2'."]


def test_standalone_missing_library_directs_to_python_install(monkeypatch) -> None:
    import utils.optional_dependencies as deps

    console = _FakeConsole("")
    installs: list[str] = []
    _standalone(monkeypatch)
    monkeypatch.setattr(deps, "is_library_available", lambda _name: False)
    monkeypatch.setattr(
        deps, "install_library", lambda name: installs.append(name) or True
    )

    result = deps.handle_missing_library(
        "cv2", console=console, command="capture_webcam_image"
    )

    assert result is False
    assert installs == []
    assert console.prompts == []
    assert console.output[0] == ("Command 'capture_webcam_image' needs library 'cv2'.")
    assert console.output[1] == (
        "The standalone binary cannot load packages installed in host Python. "
        "Use the Python 3.14 install instead:\n"
        "python3.14 -m pip install 'private-agent[media] @ "
        "git+https://github.com/ZieganWesley/Private_Agent.git@main'"
    )
    assert console.output[2] == (
        "Command 'capture_webcam_image' omitted: library 'cv2' is not installed."
    )


def test_standalone_library_without_extra_uses_core_python_install(
    monkeypatch,
) -> None:
    import utils.optional_dependencies as deps

    console = _FakeConsole("")
    _standalone(monkeypatch)
    monkeypatch.setattr(deps, "is_library_available", lambda _name: False)

    result = deps.handle_missing_library(
        "tree_sitter", console=console, command="index_repository"
    )

    assert result is False
    assert console.output[1] == (
        "The standalone binary cannot load packages installed in host Python. "
        "Use the Python 3.14 install instead:\n"
        "python3.14 -m pip install "
        "git+https://github.com/ZieganWesley/Private_Agent.git@main"
    )


def test_non_interactive_missing_library_omits_without_prompt(monkeypatch) -> None:
    import utils.optional_dependencies as deps

    console = _FakeConsole("")
    installs: list[str] = []
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: False))
    monkeypatch.setattr(deps, "is_library_available", lambda _name: False)
    monkeypatch.setattr(
        deps, "install_library", lambda name: installs.append(name) or True
    )

    result = deps.handle_missing_library(
        "cv2", console=console, command="capture_webcam_image"
    )

    assert result is False
    assert installs == []
    assert console.prompts == []
    assert console.output == [
        "Command 'capture_webcam_image' needs library 'cv2'.",
        "Command 'capture_webcam_image' omitted: library 'cv2' is not installed.",
    ]


def test_standalone_non_interactive_still_gives_python_install_message(
    monkeypatch,
) -> None:
    import utils.optional_dependencies as deps

    console = _FakeConsole("")
    installs: list[str] = []
    _standalone(monkeypatch)
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: False))
    monkeypatch.setattr(deps, "is_library_available", lambda _name: False)
    monkeypatch.setattr(
        deps, "install_library", lambda name: installs.append(name) or True
    )

    result = deps.handle_missing_library(
        "cv2", console=console, command="capture_webcam_image"
    )

    assert result is False
    assert installs == []
    assert console.prompts == []
    assert "Use the Python 3.14 install instead" in console.output[1]
    assert console.output[-1] == (
        "Command 'capture_webcam_image' omitted: library 'cv2' is not installed."
    )


def test_failed_automatic_install_guides_manual_install_and_rechecks(
    monkeypatch,
) -> None:
    import utils.optional_dependencies as deps

    console = _FakeConsole(["y", ""])
    checks = iter([False, True])
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr(deps, "is_library_available", lambda _name: next(checks))
    monkeypatch.setattr(deps, "install_library", lambda _name: False)

    result = deps.handle_missing_library(
        "cv2", console=console, command="capture_webcam_image"
    )

    assert result is True
    assert console.output[1] == (
        "Automatic install failed. Install 'opencv-python-headless' manually with: "
        f"{sys.executable} -m pip install opencv-python-headless"
    )
    assert console.output[2] == "Library 'cv2' is now available."
    assert len(console.prompts) == 2


def test_failed_automatic_install_still_missing_omits_command(monkeypatch) -> None:
    import utils.optional_dependencies as deps

    console = _FakeConsole(["y", ""])
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr(deps, "is_library_available", lambda _name: False)
    monkeypatch.setattr(deps, "install_library", lambda _name: False)

    result = deps.handle_missing_library(
        "cv2", console=console, command="capture_webcam_image"
    )

    assert result is False
    assert console.output[-1] == (
        "Command 'capture_webcam_image' omitted: library 'cv2' is still not installed."
    )


def test_import_optional_library_reimports_after_confirm(monkeypatch) -> None:
    import types

    import utils.optional_dependencies as deps

    module = types.ModuleType("cv2")
    attempts: list[str] = []

    def fake_import(name: str):
        attempts.append(name)
        if len(attempts) == 1:
            raise ImportError(name)
        return module

    monkeypatch.setattr(deps.importlib, "import_module", fake_import)
    monkeypatch.setattr(deps, "_prompt_missing_library", lambda *a, **k: True)

    result = deps.import_optional_library("cv2", command="capture_webcam_image")

    assert result is module
    assert attempts == ["cv2", "cv2"]
