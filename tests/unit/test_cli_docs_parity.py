"""Docs-to-CLI parity guard.

Every flag listed in ``docs/features.md`` must be accepted by the shipped
parser. The previous drift (documented flags that did not exist) passed tests
because the alias test listed flags by hand; this test derives the list from
the documentation instead.
"""

from __future__ import annotations

import pathlib
import re
import sys

import pytest

import cli

FEATURES_DOC = pathlib.Path(__file__).resolve().parents[2] / "docs" / "features.md"


def _documented_flags() -> set[str]:
    text = FEATURES_DOC.read_text(encoding="utf-8")
    return set(re.findall(r"--[a-z][a-z0-9-]*", text))


def test_documented_flags_are_real_cli_options(monkeypatch, capsys):
    flags = _documented_flags()
    assert "--doctor" in flags
    monkeypatch.setattr(sys, "argv", ["private-agent", "--help"])

    with pytest.raises(SystemExit) as exit_info:
        cli.main()

    assert exit_info.value.code == 0
    help_text = capsys.readouterr().out
    missing = sorted(flag for flag in flags if flag not in help_text)
    assert missing == []


def test_session_alias_is_mutually_exclusive_with_continue(monkeypatch):
    monkeypatch.setattr(
        sys, "argv", ["private-agent", "--session", "session_a", "--continue"]
    )

    with pytest.raises(SystemExit) as exit_info:
        cli.main()

    assert exit_info.value.code == 2
