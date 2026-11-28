"""Startup framing renderables: section rules and key/value summaries."""

from __future__ import annotations

import io

from rich.console import Console

from agent import runtime
from agent.interactive import (
    SESSION_COMMANDS,
    SLASH_COMMANDS,
    format_help,
    resolve_footer_command,
)
from ui.startup import (
    COMMAND_FOOTER,
    advertised_commands,
    capability_icons,
    field_text,
    figlet_banner,
    key_value_columns,
    ready_header,
    runtime_info_panel,
    startup_rule,
    startup_section,
)


def _render(renderable, width: int = 80) -> str:
    buffer = io.StringIO()
    Console(file=buffer, width=width, no_color=True).print(renderable)
    return buffer.getvalue()


def test_banner_renders_ascii_art_and_subtitle():
    rendered = _render(figlet_banner(), width=100)

    assert (
        "READY · Local-first AI assistant with repository intelligence, memory and tools"
        in rendered
    )
    assert "\u2502" in rendered or "\u2503" in rendered
    # Pyfiglet's slant font draws the title; the plain title is not printed.
    assert "Private Agent" not in rendered


def test_banner_falls_back_to_plain_title_in_a_narrow_window():
    rendered = _render(figlet_banner(width=50), width=50)

    assert "PRIVATE AGENT" in rendered
    assert "\u2588" not in rendered


def test_startup_rule_names_the_section():
    rendered = _render(startup_rule("Configuration"))
    assert "Configuration" in rendered
    assert "\u2500" in rendered


def test_every_field_reaches_the_summary():
    rendered = _render(
        startup_section(
            "Configuration",
            (
                ("Config file", "/tmp/private_config.json"),
                ("RAG documents", "not configured"),
                ("Skills", "/tmp/skills"),
            ),
        )
    )
    for expected in (
        "Config file:",
        "/tmp/private_config.json",
        "RAG documents:",
        "not configured",
        "Skills:",
        "/tmp/skills",
    ):
        assert expected in rendered, expected


def test_long_paths_fold_instead_of_truncating():
    path = "/home/someone/projects/private-agent/private_config.json"
    rendered = _render(
        startup_section("Configuration", (("Config file", path),)),
        width=40,
    )
    assert "\u2026" not in rendered
    assert "".join(rendered.split()).count("private_config.json") == 1
    assert max(len(line) for line in rendered.splitlines()) <= 40


def test_field_text_never_treats_a_value_as_markup():
    rendered = _render(key_value_columns((("Model", "[bold]evil[/bold]"),)))
    assert "[bold]evil[/bold]" in rendered


def test_summary_renders_on_a_console_without_the_theme():
    # A bare Console does not know the application theme: unknown style names
    # would raise MissingStyle, so every lookup must carry a fallback.
    rendered = _render(field_text("Model", "m"), width=20)
    assert "Model: m" in rendered


def test_runtime_info_panel_shows_runtime_facts_and_capability_icons():
    rendered = _render(
        runtime_info_panel(
            model="local-model",
            provider="Local (llama.cpp)",
            permission="Auto",
            isolation="Available — bubblewrap + prlimit",
            workspace="/work/project",
            rag="/work/rag",
            rag_active=True,
            skills=3,
            capabilities={
                "tools": "yes",
                "function_calls": "unknown",
                "structured_output": "no",
                "thinking": "yes",
                "vision": "no",
                "audio": "unknown",
            },
        ),
        width=120,
    )

    for expected in (
        "Model & Runtime Info",
        "local-model",
        "Local (llama.cpp)",
        "Auto",
        "Available — bubblewrap + prlimit",
        "/work/project",
        "/work/rag",
        "active",
        COMMAND_FOOTER,
    ):
        assert expected in rendered, expected

    for capability in (
        "tools=yes",
        "function_calls=unknown",
        "structured_output=no",
        "thinking=yes",
        "vision=no",
        "audio=unknown",
    ):
        assert capability in rendered, capability
    assert rendered.count("Commands: /help") == 1


def test_runtime_info_panel_keeps_values_literal():
    rendered = _render(
        runtime_info_panel(
            model="[bold]evil[/bold]",
            provider="Local",
            permission="Full",
            isolation="unavailable",
            workspace="[red]/work[/red]",
            rag="[not-a-style]/rag",
            rag_active=False,
            skills=0,
            capabilities={},
        ),
        width=120,
    )

    assert "[bold]evil[/bold]" in rendered
    assert "[red]/work[/red]" in rendered
    assert "[not-a-style]/rag" in rendered
    assert "🔧❓➖🧠🙈🔇" not in rendered
    assert "inactive" in rendered
    assert "0 · —" in rendered


def test_every_advertised_command_has_a_live_session_dispatch():
    import inspect

    advertised = advertised_commands()
    handlers = {**SLASH_COMMANDS, **SESSION_COMMANDS}
    help_text = format_help()
    session_source = inspect.getsource(runtime._run_agent_cli_session)

    assert advertised
    for command in advertised:
        action = resolve_footer_command(command)
        assert action is not None, f"{command} has no session action"
        assert command in handlers, f"{command} has no handler registry entry"
        assert command in help_text, f"{command} is missing from /help"
        # The resolver alone is not enough: the session loop must contain the
        # branch that consumes this action.
        assert f'_footer_action == "{action}"' in session_source, (
            f"{command} resolves to {action!r}, but the session loop has no "
            "dispatch branch for it"
        )


def test_removed_footer_commands_are_no_longer_advertised():
    removed = {"/mode", "/net", "/up", "/down"}
    advertised = set(advertised_commands())

    assert removed.isdisjoint(advertised)
    for command in removed:
        assert command not in COMMAND_FOOTER
    # /up and /down remain supported scroll commands in /help; /mode and /net
    # were removed from both the footer and the command inventory.
    assert "/mode" not in format_help()
    assert "/net" not in format_help()
    assert resolve_footer_command("/mode") is None
    assert resolve_footer_command("/net") is None


def test_capability_icons_uses_unknown_and_no_states():
    assert capability_icons(None) == "🚫➖➖➖🙈🔇"
    assert capability_icons({"tools": "unknown", "vision": "yes"}) == "🛠️➖➖➖👁️🔇"


def test_runtime_info_panel_stacks_key_values_on_narrow_terminals():
    workspace = "/home/agent/workspaces/private-agent-release-candidate"
    rendered = _render(
        runtime_info_panel(
            model="local-model",
            provider="Local (llama.cpp)",
            permission="Auto",
            isolation="Available — bubblewrap + prlimit",
            workspace=workspace,
            rag="disabled",
            rag_active=False,
            skills=3,
            capabilities={"tools": "yes"},
            width=80,
        ),
        width=80,
    )

    assert workspace in rendered
    assert "Skills / Caps 3 · tools=yes" in rendered


def test_ready_header_combines_banner_panel_and_command_footer():
    rendered = _render(
        ready_header(
            model="local-model",
            provider="Local (llama.cpp)",
            permission="Auto",
            isolation="Available — bubblewrap + prlimit",
            workspace="/work/project",
            rag="/work/rag",
            rag_active=True,
            skills=3,
            capabilities={"tools": "yes"},
        ),
        width=120,
    )

    for expected in (
        "READY · Local-first AI assistant with repository intelligence, memory and tools",
        "Model & Runtime Info",
        "local-model",
        COMMAND_FOOTER,
    ):
        assert expected in rendered, expected

    assert rendered.count("Commands: /help") == 1
