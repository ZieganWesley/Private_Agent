"""Focused contracts for the PROD_UI migration phases."""

from __future__ import annotations

from io import StringIO
from types import SimpleNamespace

from rich.console import Console
from rich.text import Text

from agent.interactive import SESSION_COMMANDS, SLASH_COMMANDS, format_help
from agent.session_stats import SessionStats, build_stats_table
from ui.chat_screen import ChatScreenUI
from ui.session_presentation import SessionPresentation
from ui.startup import COMMAND_FOOTER, advertised_commands
from ui.transcript_model import TranscriptModel


def _setup(**overrides):
    values = {
        "docs_input": "/work/rag",
        "is_rag_active": True,
        "rag_enabled": True,
        "rag_detail": "",
        "workspace_label": "/work/project",
        "workspace_enabled": True,
        "rag_label": "/work/rag",
        "permission_mode": "auto",
        "session_id": "session_1",
        "mode_label": "[info]Private Agent[/info]",
        "thinking_enabled": True,
        "thinking_effort": "high",
        "loaded_skills": {"one": object()},
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _selection(**overrides):
    values = {
        "provider_type": "local",
        "selected_model": "local-model",
        "selected_local_runtime": SimpleNamespace(name="llama.cpp"),
        "capabilities": {"tools": "yes"},
        "chat_history": [object(), object()],
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _render(renderable, width: int = 120) -> str:
    output = StringIO()
    Console(file=output, width=width, no_color=True).print(renderable)
    return output.getvalue()


def test_presentation_derives_real_labels_and_three_rag_states():
    presentation = SessionPresentation.from_setup(_setup(), _selection())

    assert presentation.provider == "Local (llama.cpp)"
    assert presentation.model == "local-model"
    assert presentation.workspace == "/work/project"
    assert presentation.mode == "Private Agent"
    assert presentation.resumed_messages == 2
    assert presentation.rag_status() == "active"
    assert presentation.ready_header()

    inactive = SessionPresentation.from_setup(
        _setup(is_rag_active=False, rag_detail="index unavailable"), _selection()
    )
    disabled = SessionPresentation.from_setup(
        _setup(rag_enabled=False, rag_label=""), _selection()
    )
    assert inactive.rag_status() == "inactive (index unavailable)"
    assert disabled.rag_status() == "disabled"


def test_presentation_is_the_ready_header_source():
    presentation = SessionPresentation.from_setup(_setup(), _selection())
    rendered = _render(presentation.ready_header(width=120))

    assert "Model & Runtime Info" in rendered
    assert "local-model" in rendered
    assert "/work/project" in rendered
    assert COMMAND_FOOTER in rendered


def test_transcript_model_append_stream_and_banner_reset():
    model = TranscriptModel(limit=4)
    model.append("user", Text("first"))
    model.replace_streaming(Text("streaming"), content="streaming")
    model.append("assistant", Text("second"))

    assert [block.plain for block in model.visible_blocks()] == ["first", "second"]
    assert model.streaming is not None
    assert model.streaming.content == "streaming"

    model.clear_with_banner(Text("banner"))
    assert [block.plain for block in model.visible_blocks()] == ["banner"]
    assert model.streaming is None

    for index in range(8):
        model.append("user", Text(str(index)))
    assert len(model) == 4
    assert [block.plain for block in model.visible_blocks()] == ["4", "5", "6", "7"]


def test_chat_screen_owns_the_transcript_and_reseeds_its_banner():
    console = Console(file=StringIO(), width=100, height=30, no_color=True)
    banner = Text("READY")
    screen = ChatScreenUI(console, banner=banner)

    assert screen.transcript.visible_blocks() == [banner]
    screen.add_user("hello")
    screen.reset_with_banner()
    assert screen.transcript.visible_blocks() == [banner]


def test_statistics_use_three_sections_and_show_zero_accuracy():
    stats = SessionStats()
    rendered = _render(
        build_stats_table(
            stats,
            {
                "SQL session ID": "session_1",
                "Model provider": "Local (llama.cpp)",
                "Model": "local-model",
            },
        )
    )

    for heading in (
        "Session & Environment",
        "Timing & Tokens",
        "Model, Tools & Memory",
    ):
        assert heading in rendered
    assert "Token accuracy" in rendered
    assert "0 of 0 call(s) estimated" in rendered
    assert "SQL session ID" in rendered
    assert "Model, Tools & Memory" in rendered


def test_footer_and_help_share_a_live_command_inventory():
    handlers = {**SLASH_COMMANDS, **SESSION_COMMANDS}
    help_text = format_help()

    assert advertised_commands()
    for command in advertised_commands(COMMAND_FOOTER):
        assert command in handlers, command
        assert command in help_text, command
    for command in ("/think", "/top", "/bottom", "/up", "/down"):
        assert command in handlers, command
