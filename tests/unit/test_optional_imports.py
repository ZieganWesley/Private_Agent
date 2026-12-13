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
