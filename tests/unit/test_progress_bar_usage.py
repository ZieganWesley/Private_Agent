from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ALLOWED = {"src/ui/progress.py", "src/ui/context_view.py"}


def test_no_direct_rich_progress_bar_imports_outside_shared_helper():
    offenders = []
    for path in ROOT.joinpath("src").rglob("*.py"):
        rel = path.relative_to(ROOT).as_posix()
        if rel in ALLOWED:
            continue
        text = path.read_text(encoding="utf-8")
        if "rich.progress_bar" in text or "ProgressBar" in text:
            offenders.append(rel)
    assert not offenders, f"Use ui.progress instead: {offenders}"
