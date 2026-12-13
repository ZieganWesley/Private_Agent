"""Boundary guards for the UI package (Part B7)."""

from __future__ import annotations

from pathlib import Path

from rich.console import Console

from ui import SessionUI


def test_gauge_glyphs_and_tokens_only_live_under_ui():
    root = Path("src")
    ui_dir = root / "ui"
    forbidden_tokens = ["\u25b0", "\u25b1", "GAUGE_FILLED", "GAUGE_EMPTY"]
    offenders = []
    for path in root.rglob("*.py"):
        if ui_dir in path.parents or path == ui_dir:
            continue
        # skip bytecode caches
        if "__pycache__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        for token in forbidden_tokens:
            if token in text:
                offenders.append((str(path), token))
    assert not offenders, f"gauge tokens outside ui/: {offenders}"

    # context_bar must not be called outside ui/.
    call_offenders = []
    for path in root.rglob("*.py"):
        if ui_dir in path.parents or path == ui_dir:
            continue
        if "__pycache__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        if "context_bar(" in text:
            call_offenders.append(str(path))
    assert not call_offenders, f"context_bar() calls outside ui/: {call_offenders}"


def test_runtime_has_no_old_chrome_labels():
    text = Path("src/agent/runtime.py").read_text(encoding="utf-8")
    for label in ("[Latency]", "[Generation]", "Working", "[Context State]"):
        assert label not in text, f"old chrome label {label!r} still in runtime.py"
    assert 'console.print(f"[dim]model=' not in text


def test_scripted_turn_prints_one_turn_line_with_ribbon_last(monkeypatch):
    monkeypatch.setenv("NO_COLOR", "1")
    console = Console(record=True, width=200)
    ui = SessionUI(console=console)
    ui.bind(model="m", permission="auto", output_tokens=10)
    ui.set_context(2, 10)
    report = ui.turn_started("hi")
    ui.turn_finished(report)
    text = console.export_text()
    assert text.count("[Turn]") == 1
    assert "ETA" not in text
    assert "Working" not in text
    lines = [line for line in text.splitlines() if line.strip()]
    assert lines, "no output produced"
    assert any("[Turn]" in line for line in lines), "turn summary missing"
    # One ribbon per turn, and it closes the turn (Mode B contract).
    ribbons = [line for line in lines if "Model: m" in line]
    assert len(ribbons) == 1, f"expected one ribbon per turn: {ribbons}"
    assert ribbons[0] in lines[-1], f"ribbon not last: {lines[-1]!r}"


# Allowlist of src/agent modules that currently call console.print directly.
# Ratchet: new modules must route through SessionUI; shrinking this list is fine.
_CONSOLE_PRINT_ALLOWLIST = {
    "src/agent/command_dispatch.py",
    "src/agent/learning.py",
    "src/agent/memory_context.py",
    "src/agent/model_selection.py",
    "src/agent/permissions.py",
    "src/agent/prompts.py",
    "src/agent/provider_selection.py",
    "src/agent/providers/core.py",
    "src/agent/providers/provider_fallback.py",
    "src/agent/providers/provider_resume.py",
    "src/agent/runtime.py",
    "src/agent/session/session_summary.py",
    "src/agent/session/session_run_turns.py",
    "src/agent/session/session_shutdown_session.py",
    "src/agent/session/session_turn_commands.py",
    "src/agent/streaming.py",
    "src/agent/task_commands.py",
    "src/agent/task_lease.py",
    "src/agent/text_planning.py",
    "src/agent/tool_display.py",
    "src/agent/turn_executor.py",
}


def test_no_new_console_print_in_agent():
    offenders = []
    for path in Path("src/agent").rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        if "console.print" in text and str(path) not in _CONSOLE_PRINT_ALLOWLIST:
            offenders.append(str(path))
    assert not offenders, f"new console.print in agent modules: {offenders}"
