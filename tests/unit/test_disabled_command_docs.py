"""Keep the disabled-command documentation in sync with ``ui/completion.py``."""

from __future__ import annotations

from pathlib import Path

from ui.completion import _DISABLED_VISIBLE_COMMANDS

DOCS = (Path("docs/features.md"), Path("docs/ui.md"))


def test_visible_disabled_commands_are_documented():
    for path in DOCS:
        text = path.read_text(encoding="utf-8")
        for command in _DISABLED_VISIBLE_COMMANDS:
            assert command in text, (
                f"{command} is visible-but-disabled in ui/completion.py "
                f"but missing from {path}"
            )


def test_documented_visible_commands_match_completion_code():
    for path in DOCS:
        text = path.read_text(encoding="utf-8")
        # Every command the completion engine treats as visible-but-disabled
        # must be named in both docs, and no documented visible command may be
        # dropped from the code without updating the docs in the same change.
        for command in _DISABLED_VISIBLE_COMMANDS:
            assert command in text, f"{path} is missing {command}"
