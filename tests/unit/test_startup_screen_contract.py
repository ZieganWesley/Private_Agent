"""Startup screen contract, checked through the real ``ui.startup`` module.

These tests import the shipped module (no stubs, no source re-reading) and pin
the reference UI's ready screen: one key/value row per fact, values that fold
instead of truncating, and the command footer riding the runtime panel.
"""

from __future__ import annotations

import io
from types import SimpleNamespace

import pytest
from rich.console import Console
from sandbox import SandboxManager

from ui.session_presentation import SessionPresentation
from ui.startup import COMMAND_FOOTER, figlet_banner, ready_header, runtime_info_panel

LABELS = (
    "Model",
    "Provider",
    "Permission",
    "Isolation",
    "Workspace",
    "RAG Dir",
    "Local RAG",
    "Skills / Caps",
)
# The workspace used by the PROD_UI fixture's startup-screen checks.
FIXTURE_WORKSPACE = "/home/agent/workspaces/private-agent-release-candidate"
# A genuinely long workspace: narrow enough to fold at 80/100, whole at 120+.
DEEP_WORKSPACE = FIXTURE_WORKSPACE + "/projects/experiments/2026-11/alpha"
ISOLATION = "Available — bubblewrap + prlimit"
CAPABILITIES = {
    "tools": "yes",
    "function_calls": "yes",
    "structured_output": "yes",
    "thinking": "yes",
    "vision": "no",
    "audio": "no",
}
CAPS_TEXT = ", ".join(f"{key}={value}" for key, value in CAPABILITIES.items())
WIDTHS = (80, 100, 120, 160)


def _render(renderable, width: int) -> str:
    buffer = io.StringIO()
    Console(file=buffer, width=width, no_color=True).print(renderable)
    return buffer.getvalue()


def _panel(workspace: str, width: int):
    return runtime_info_panel(
        model="local-model",
        provider="Local (llama.cpp)",
        permission="Auto",
        isolation=ISOLATION,
        workspace=workspace,
        rag=workspace + "/.private-agent/rag/docs",
        rag_active=False,
        rag_enabled=False,
        rag_detail="disabled",
        skills=3,
        capabilities=dict(CAPABILITIES),
        width=width,
    )


def _body(line: str) -> str:
    line = line[1:] if line.startswith("│") else line
    return line[:-1] if line.endswith("│") else line


def _facts(frame: str) -> tuple[dict[str, list[str]], list[str], list[str]]:
    """Split a rendered panel into fact rows, their order and border lines."""
    facts: dict[str, list[str]] = {}
    order: list[str] = []
    borders: list[str] = []
    current: str | None = None
    for raw in frame.splitlines():
        body = _body(raw)
        stripped = body.strip()
        if not stripped or stripped[0] in "╭╰─":
            if stripped.startswith("╰"):
                borders.append(stripped)
            current = None
            continue
        label = next((name for name in LABELS if stripped.startswith(name + " ")), None)
        if label is not None:
            current = label
            order.append(label)
            facts[label] = [body[len(body) - len(body.lstrip()) + len(label) :].strip()]
        elif current is not None:
            facts[current].append(stripped)
    return facts, order, borders


def _unwrapped(text: str) -> str:
    return "".join(text.split())


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("workspace", [FIXTURE_WORKSPACE, DEEP_WORKSPACE])
def test_runtime_panel_is_one_row_per_fact_at_every_width(width, workspace):
    frame = _render(_panel(workspace, width), width)
    facts, order, borders = _facts(frame)

    assert order == list(LABELS)
    # Every row is exactly the target width, so the panel never overflows.
    assert {len(line) for line in frame.splitlines()} == {width}

    for label, value in (
        ("Model", "local-model"),
        ("Provider", "Local (llama.cpp)"),
        ("Permission", "Auto"),
        ("Isolation", ISOLATION),
        ("Workspace", workspace),
        ("RAG Dir", workspace + "/.private-agent/rag/docs"),
        ("Local RAG", "disabled"),
        ("Skills / Caps", f"3 · {CAPS_TEXT}"),
    ):
        # Folded lines rejoin to the whole value: nothing is ever truncated.
        assert _unwrapped("".join(facts[label])) == _unwrapped(value), label

    # No two facts share a row, and Isolation never folds.
    for line in frame.splitlines():
        assert not ("Model" in line and "Workspace" in line), line
    assert len(facts["Isolation"]) == 1

    # The command footer is attached to the panel exactly once.
    assert frame.count("Commands: /help") == 1
    assert any("Commands: /help" in border for border in borders)


@pytest.mark.parametrize("width", (120, 160))
def test_wide_terminals_keep_long_values_whole(width):
    frame = _render(_panel(DEEP_WORKSPACE, width), width)
    facts, _order, _borders = _facts(frame)

    assert len(facts["Workspace"]) == 1
    assert len(facts["Skills / Caps"]) == 1
    assert _unwrapped(COMMAND_FOOTER) in _unwrapped(frame)


@pytest.mark.parametrize("width", (80, 100))
def test_narrow_terminals_fold_the_long_workspace(width):
    frame = _render(_panel(DEEP_WORKSPACE, width), width)
    facts, _order, _borders = _facts(frame)

    # The fixture folds a value only because it is wider than the panel.
    assert len(facts["Workspace"]) > 1
    assert len(facts["Skills / Caps"]) > 1


def test_ready_header_puts_the_banner_above_the_runtime_panel():
    width = 120
    frame = _render(
        ready_header(
            model="local-model",
            provider="Local (llama.cpp)",
            permission="Auto",
            isolation=ISOLATION,
            workspace=FIXTURE_WORKSPACE,
            rag="/work/rag",
            rag_active=True,
            skills=3,
            capabilities=dict(CAPABILITIES),
            width=width,
        ),
        width,
    )

    assert "READY · Local-first AI assistant" in frame
    assert frame.count("Model & Runtime Info") == 1
    assert frame.index("READY") < frame.index("Model & Runtime Info")
    assert frame.count("Commands: /help") == 1
    assert {len(line) for line in frame.splitlines()} == {width}


def test_banner_falls_back_to_plain_title_when_the_art_does_not_fit():
    narrow = _render(figlet_banner(title="Private Agent", width=40), 40)
    assert "PRIVATE AGENT" in narrow


def test_launch_screen_is_the_presentation_ready_header(monkeypatch, tmp_path):
    """The banner the runtime hands to the chat surface is the ready header."""
    from agent import session_orchestration

    monkeypatch.setattr(
        SandboxManager, "get_root", classmethod(lambda cls: tmp_path)
    )
    captured: dict[str, object] = {}

    def fake_start_session_surface(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(), None

    monkeypatch.setattr(
        "ui.session_ui.start_session_surface", fake_start_session_surface
    )
    setup = SimpleNamespace(
        rag_label=str(tmp_path / "rag"),
        rag_enabled=True,
        workspace_label=str(tmp_path / "workspace"),
        workspace_enabled=True,
        permission_mode="auto",
        session_id="session_1",
        mode_label="[info]Private Agent[/info]",
        thinking_enabled=False,
        thinking_effort="med",
        loaded_skills={},
        is_rag_active=True,
        rag_detail="",
    )
    selection = SimpleNamespace(
        provider_type="local",
        selected_model="local-model",
        selected_local_runtime=SimpleNamespace(name="llama.cpp"),
        capabilities={"tools": "yes"},
        chat_history=[],
    )

    presentation = SessionPresentation.for_runtime(setup, selection)
    session_orchestration.start_chat_surface(
        setup=setup,
        selection=selection,
        console=Console(file=io.StringIO(), width=120, no_color=True),
        model="local-model",
        permission="auto",
        provider="Local (llama.cpp)",
        thinking_enabled=False,
        thinking_effort="med",
        skills={},
        capabilities={"tools": "yes"},
        rag_active=True,
        input_history=None,
        non_interactive=False,
        llm=None,
        show_welcome=False,
    )

    banner = captured["banner"]
    rendered = _render(banner, 120)
    # The launch banner is exactly the presentation's ready header.
    assert _unwrapped(rendered) == _unwrapped(
        _render(presentation.ready_header(width=120), 120)
    )
    for expected in (
        "READY · Local-first AI assistant",
        "Model & Runtime Info",
        "local-model",
        "Local (llama.cpp)",
        str(tmp_path / "workspace"),
        COMMAND_FOOTER,
    ):
        assert expected in rendered, expected
