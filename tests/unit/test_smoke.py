"""Smoke tests for the shipped import surface and the CLI entrypoint."""

from __future__ import annotations

import importlib
import sys

import pytest


@pytest.mark.parametrize(
    "module",
    (
        "cli",
        "config",
        "agent.runtime",
        "database",
        "providers",
        "rag",
        "sandbox",
        "tools",
        "ui.chat_screen",
        "ui.power_profile",
    ),
)
def test_core_module_imports(module):
    assert importlib.import_module(module) is not None


def test_cli_help_exits_cleanly(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["private-agent", "--help"])

    with pytest.raises(SystemExit) as exit_info:
        from cli import main

        main()

    assert exit_info.value.code == 0
    help_text = capsys.readouterr().out
    for option in (
        "--resume",
        "--continue",
        "--list-sessions",
        "--provider",
        "--model",
        "--rag",
        "--doctor",
    ):
        assert option in help_text
