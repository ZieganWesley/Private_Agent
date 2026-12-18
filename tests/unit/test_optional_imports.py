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

    def print(self, text: str) -> None:
        self.output.append(text)

    def input(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if len(self.answers) > 1:
            return self.answers.pop(0)
        return self.answers[0] if self.answers else ""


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


def test_manual_install_command_uses_host_python_for_standalone_binary(
    monkeypatch,
) -> None:
    import utils.optional_dependencies as deps

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(
        deps.shutil,
        "which",
        lambda name: "/opt/python/bin/python3" if name == "python3" else None,
    )

    assert (
        deps.manual_install_command("faster_whisper")
        == "/opt/python/bin/python3 -m pip install faster-whisper"
    )


def test_standalone_accept_shows_manual_command_and_rechecks(monkeypatch) -> None:
    import utils.optional_dependencies as deps

    console = _FakeConsole(["y", ""])
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr(
        deps.shutil,
        "which",
        lambda name: "/usr/bin/python3" if name == "python3" else None,
    )
    monkeypatch.setattr(deps, "is_library_available", lambda _name: False)
    monkeypatch.setattr(
        deps,
        "install_library",
        lambda _name: (_ for _ in ()).throw(AssertionError("pip must not run")),
    )

    result = deps.handle_missing_library(
        "cv2", console=console, command="capture_webcam_image"
    )

    assert result is False
    output = "\n".join(console.output)
    assert "standalone binary" in output
    assert (
        "Install package 'opencv-python-headless' manually with: "
        "/usr/bin/python3 -m pip install opencv-python-headless" in output
    )
    assert "Press Enter after installing" in console.prompts[1]
    assert (
        "Command 'capture_webcam_image' omitted: library 'cv2' "
        "is still not installed." in output
    )


def test_standalone_accept_runs_command_after_confirm_back(monkeypatch) -> None:
    import utils.optional_dependencies as deps

    console = _FakeConsole(["y", ""])
    checks = {"count": 0}

    def available(_name: str) -> bool:
        checks["count"] += 1
        return checks["count"] > 1

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr(
        deps.shutil,
        "which",
        lambda name: "/usr/bin/python3" if name == "python3" else None,
    )
    monkeypatch.setattr(deps, "is_library_available", available)

    result = deps.handle_missing_library(
        "cv2", console=console, command="capture_webcam_image"
    )

    assert result is True
    assert "Library 'cv2' is now available." in console.output
    assert not any("omitted" in line for line in console.output)


def test_standalone_confirm_back_omit_prints_omission(monkeypatch) -> None:
    import utils.optional_dependencies as deps

    console = _FakeConsole(["y", "n"])
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr(
        deps.shutil,
        "which",
        lambda name: "/usr/bin/python3" if name == "python3" else None,
    )
    monkeypatch.setattr(deps, "is_library_available", lambda _name: False)

    result = deps.handle_missing_library(
        "cv2", console=console, command="capture_webcam_image"
    )

    assert result is False
    assert console.output[-1] == (
        "Command 'capture_webcam_image' omitted: library 'cv2' is not installed."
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
    monkeypatch.setattr(deps, "handle_missing_library", lambda *a, **k: True)

    result = deps.import_optional_library("cv2", command="capture_webcam_image")

    assert result is module
    assert attempts == ["cv2", "cv2"]
