"""PTY proof that a real RAG folder can be picked and indexed after confirmation
without bleeding configuration/RAG startup text onto the chat page."""

from __future__ import annotations

import sys

import pytest
from pty_cli import PROMPT_MARKER, ansi_screen, plain_text, run_cli_in_pty

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="PTY tests require a POSIX terminal"
)


def test_pty_real_rag_folder_picked_and_indexed_after_confirmation(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    rag_dir = run_dir / "ragdocs"
    rag_dir.mkdir()
    (rag_dir / "note.md").write_text(
        "RAG startup bleed verification document.\n", encoding="utf-8"
    )

    raw, _ = run_cli_in_pty(
        tmp_path,
        width=100,
        cwd=run_dir,
        script_dir=tmp_path,
        replies=(
            (b"Select a number", b"c\r"),
            (b"Select a number", b"t\r"),
            (b"Enter directory path", f"{rag_dir}\r".encode()),
            (b"Select a number", b"c\r"),
            (b"Enter chat window now?", b"y\r"),
            (PROMPT_MARKER, b"exit\r"),
        ),
        reply_delay=2.0,
        extra_env={
            "PA_PTY_REAL_SETUP": "1",
            "PA_REAL_PROMPT": "1",
        },
        snapshot_path=tmp_path / "chat.raw",
        deadline_seconds=90,
    )
    plain = plain_text(raw)

    # Configuration page ran and the RAG picker was used.
    assert "Private Agent Setup" in plain, plain
    assert "Select RAG Documents Directory" in plain, plain
    assert "Configuration Complete" in plain, plain
    assert "Enter chat window now?" in plain, plain
    # Chat started afterwards.
    assert "READY · Local-first AI assistant" in plain, plain
    assert "Goodbye." in plain, plain

    # The captured chat frame must be clean: no config/RAG startup bleed and
    # a single conversation surface plus a single ribbon.
    snapshot = tmp_path / "chat.raw"
    assert snapshot.exists(), "chat snapshot was not captured"
    screen = ansi_screen(snapshot.read_text(encoding="utf-8", errors="replace"))
    for forbidden in (
        "Private Agent Setup",
        "Configuration Complete",
        "Enter chat window now?",
        "Indexing local knowledge base",
        "langchain-chroma",
        "keyword search only",
        "RAG warning",
        "RAG disabled",
    ):
        assert forbidden not in screen, (forbidden, screen)
    assert screen.count("Conversation") == 1, screen
    assert screen.count("Live Status Ribbon") == 1, screen
    assert "You ›" in screen, screen
