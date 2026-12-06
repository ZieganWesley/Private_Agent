"""Manual UI self-check entry point, kept outside the shipped package.

This script exercises the terminal UI in isolation, without starting the
agent. Run it with ``python scripts/ui_check.py``. It is not part of the
``private-agent`` wheel, so no development-only entry point ships to users.
"""

from __future__ import annotations

import io
import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from rich.color import Color, ColorType
from rich.console import Console

from ui.chat_ui import ChatTranscript
from ui.console import build_console
from ui.ribbon import ribbon_text, status_ribbon
from ui.session_ui import SessionUI
from ui.spinner import StatusIndicator
from ui.state import StatusState, context_bar, context_state_line
from ui.theme import (
    ACCESSIBLE_ENV,
    DARK_STYLES,
    LIGHT_MESSAGE_LEVELS,
    LIGHT_STYLES,
    MESSAGE_LEVELS,
    NO_COLOR_ENV,
    build_theme,
)


@contextmanager
def _temporary_env(**values: str) -> Iterator[None]:
    """Set environment variables for one check and restore them afterwards.

    ``run_ui_check`` runs in the same process as the caller (and the test
    suite), so leaving ``PRIVATE_AGENT_ACCESSIBLE`` behind would silently
    change every later render.
    """
    previous = {name: os.environ.get(name) for name in values}
    os.environ.update(values)
    try:
        yield
    finally:
        for name, value in previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def _render(renderable: Any, width: int) -> str:
    """Render one renderable to plain text at ``width``, without a terminal."""
    buffer = io.StringIO()
    Console(
        theme=build_theme(),
        file=buffer,
        width=width,
        no_color=True,
        force_terminal=False,
    ).print(renderable)
    return buffer.getvalue()


# Contrast audit -------------------------------------------------------
# WCAG AA floor: 4.5:1 for text and 3:1 for borders and gauges. A style is
# measured against the terminal background it is drawn on (black for the dark
# palette, white for the light one) or, for a ribbon segment, against the
# panel that hosts the line.

_AA_TEXT = 4.5
_AA_NON_TEXT = 3.0
_NON_TEXT_PREFIXES = ("border", "context.bar")
_RIBBON_PANEL_TEXT = ("ribbon.val", "ribbon.accent", "ribbon.group")
_MARKUP_WORDS = frozenset({"bold", "dim", "italic", "reverse", "underline", "strike"})
_DEPTHS = ("16-colour", "truecolor")


def _rgb(value: str, *, standard: bool) -> tuple[float, float, float]:
    """Return a colour as 0-1 sRGB, as a 16-colour terminal would show it.

    With ``standard`` a 256-colour or hex value is downgraded to the nearest
    ANSI colour first, so the audit sees what the terminal actually emits
    rather than what the theme asked for. An assumed terminal background is
    not a theme colour and is measured as given.
    """
    colour = Color.parse(value)
    if standard and colour.type != ColorType.STANDARD:
        colour = colour.downgrade(ColorType.STANDARD)
    triple = colour.get_truecolor()
    return triple.red / 255, triple.green / 255, triple.blue / 255


def _luminance(value: tuple[float, float, float]) -> float:
    """Return the WCAG relative luminance of an sRGB colour."""

    def channel(component: float) -> float:
        if component <= 0.03928:
            return component / 12.92
        return ((component + 0.055) / 1.055) ** 2.4

    red, green, blue = (channel(component) for component in value)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _contrast(
    foreground: tuple[float, float, float], background: tuple[float, float, float]
) -> float:
    """Return the WCAG contrast ratio of two sRGB colours."""
    lighter = max(_luminance(foreground), _luminance(background))
    darker = min(_luminance(foreground), _luminance(background))
    return (lighter + 0.05) / (darker + 0.05)


def _style_parts(style: str) -> tuple[str | None, str | None, bool]:
    """Split a rich style into ``(foreground, background, dim)`` names."""
    foreground: str | None = None
    background: str | None = None
    dim = False
    words = style.split()
    index = 0
    while index < len(words):
        word = words[index]
        if word == "dim":
            dim = True
            index += 1
            continue
        if word == "on" and index + 1 < len(words):
            background = words[index + 1]
            index += 2
            continue
        if word not in _MARKUP_WORDS:
            foreground = word
        index += 1
    return foreground, background, dim


def _audit_palette(
    styles: dict[str, str],
    levels: dict[str, str],
    default_background: str,
    label: str,
) -> tuple[list[str], dict[str, list[float]]]:
    """Audit one palette at both depths and return failures and minimums.

    ``minimums`` holds the lowest text and non-text ratio for each depth.
    """
    panels = {
        state: styles[f"ribbon.bg.{state}"].split("on ", 1)[1]
        for state in ("busy", "ready")
    }
    failures: list[str] = []
    minimums: dict[str, list[float]] = {
        "text": [float("inf")] * 2,
        "ui": [float("inf")] * 2,
    }
    for name, style in sorted({**styles, **levels}.items()):
        foreground, background, dim = _style_parts(style)
        if foreground is None or foreground == "default":
            # A panel fill, or the terminal's own foreground, which the
            # theme does not choose and cannot measure.
            continue
        if name.startswith(_RIBBON_PANEL_TEXT):
            background = panels[name.rsplit(".", 1)[-1]]
        required = _AA_NON_TEXT if name.startswith(_NON_TEXT_PREFIXES) else _AA_TEXT
        kind = "ui" if required == _AA_NON_TEXT else "text"
        for index, standard in enumerate((True, False)):
            foreground_rgb = _rgb(foreground, standard=standard)
            if background:
                background_rgb = _rgb(background, standard=standard)
            else:
                background_rgb = _rgb(default_background, standard=False)
            if dim:
                # Most terminals dim by about half, so audit the blended glyph.
                foreground_rgb = tuple(
                    channel * 0.5 + base * 0.5
                    for channel, base in zip(
                        foreground_rgb, background_rgb, strict=True
                    )
                )
            ratio = _contrast(foreground_rgb, background_rgb)
            minimums[kind][index] = min(minimums[kind][index], ratio)
            if ratio < required:
                failures.append(
                    f"{label} {name} at {_DEPTHS[index]}: "
                    f"{ratio:.2f}:1 below {required:.1f}:1"
                )
    return failures, minimums


def theme_contrast(console: Any = None) -> None:
    """Report and assert the WCAG AA floor at both colour depths.

    A 16-colour terminal approximates each 256-colour or hex token, so a
    palette that only clears the floor in truecolor is not accessible there.
    """
    levels = {
        "dark": {name: colour for name, (colour, _symbol) in MESSAGE_LEVELS.items()},
        "light": dict(LIGHT_MESSAGE_LEVELS),
    }
    failures: list[str] = []
    reports: list[str] = []
    for styles, background, label in (
        (DARK_STYLES, "#000000", "dark"),
        (LIGHT_STYLES, "#ffffff", "light"),
    ):
        palette_failures, minimums = _audit_palette(
            styles, levels[label], background, label
        )
        failures += palette_failures
        reports.append(
            f"{label} palette: text {minimums['text'][0]:.2f}:1 "
            f"({_DEPTHS[0]}) / {minimums['text'][1]:.2f}:1 ({_DEPTHS[1]}); "
            f"borders {minimums['ui'][0]:.2f}:1 / {minimums['ui'][1]:.2f}:1"
        )
    if console is not None:
        console.print("[dim]Contrast minima (16-colour / truecolor):[/dim]")
        for report in reports:
            console.print(f"  {report}")
    assert not failures, "low-contrast theme tokens: " + "; ".join(failures)


def run_ui_check(console: Any = None) -> int:
    """Exercise the UI components and report any rendering failure.

    Returns 0 on success, 1 on failure.
    """
    target = console if console is not None else build_console()
    failures: list[str] = []

    def record(name: str, fn) -> None:
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 - report, do not crash
            failures.append(f"{name}: {type(exc).__name__}: {exc}")

    def message_levels() -> None:
        for level in ("info", "success", "warning", "error"):
            getattr(target, level)(f"{level} message")

    def ribbon() -> None:
        state = StatusState(
            model="test-model",
            context_tokens=3,
            context_maximum=10,
            permission_mode="auto",
            output_tokens=128,
            background_processes=1,
        )
        target.print(status_ribbon(state))
        target.print(context_bar(3, 10))
        target.print(context_state_line({"tokens": 3, "max": 10}, 128))

    def colour_depths() -> None:
        """Themed renderables must survive every colour depth and no colour.

        Terminals range from truecolor to ``TERM=dumb``, and renderables are
        sometimes printed by consoles that do not know the theme names; none
        of those may crash, drop text, or leak markup.
        """
        from ui.markup import assistant_header

        state = StatusState(
            model="test-model",
            context_tokens=3,
            context_maximum=10,
            permission_mode="auto",
        )
        for depth in ("truecolor", "256", "standard"):
            for themed in (True, False):
                buffer = io.StringIO()
                depth_console = Console(
                    theme=build_theme() if themed else None,
                    file=buffer,
                    width=100,
                    color_system=depth,
                    force_terminal=True,
                )
                depth_console.print(status_ribbon(state))
                depth_console.print(assistant_header("test-model"))
                rendered = buffer.getvalue()
                label = f"{depth}{' themed' if themed else ''}"
                assert "\x1b[" in rendered, f"{label} emitted no escapes"
                assert "test-model" in rendered, f"{label} lost the model name"
                assert "[bold" not in rendered, f"{label} leaked markup"
                assert "[/" not in rendered, f"{label} leaked a closing tag"

        with _temporary_env(**{NO_COLOR_ENV: "1"}):
            buffer = io.StringIO()
            Console(file=buffer, width=100, color_system=None).print(
                status_ribbon(state)
            )
            rendered = buffer.getvalue()
        assert "\x1b[" not in rendered, "no-colour terminal received escapes"
        assert "test-model" in rendered, "no-colour terminal lost the model name"
        assert "[bold" not in rendered, "no-colour terminal leaked markup"

    def accessible() -> None:
        with _temporary_env(**{ACCESSIBLE_ENV: "1"}):
            state = StatusState(
                model="m", context_tokens=3, context_maximum=10, permission_mode="auto"
            )
            target.print(status_ribbon(state, accessible=True))
            indicator = StatusIndicator("Waiting", phase="thinking", console=target)
            rendered = indicator._render()
            assert "(thinking)" in rendered, rendered

    def ribbon_spans() -> None:
        state = StatusState(
            model="test-model",
            context_tokens=9,
            context_maximum=10,
            permission_mode="full",
        )
        styled = ribbon_text(state)
        assert styled.spans, "ribbon rendered without any styled span"
        assert styled.plain == status_ribbon(state)
        assert "\x1b[" not in _render(styled, 80)

    def help_tree_widths() -> None:
        from agent.interactive import SLASH_COMMANDS, help_renderable

        for width in (40, 80, 120):
            rendered = _render(help_renderable(), width)
            assert "\x1b[" not in rendered, f"markup leaked at width {width}"
            overlong = [line for line in rendered.splitlines() if len(line) > width]
            assert not overlong, f"width {width} produced {overlong[:1]}"
            missing = [command for command in SLASH_COMMANDS if command not in rendered]
            assert not missing, f"width {width} dropped {missing[:3]}"

    def tool_request_panel() -> None:
        from agent.tool_display import _tool_request_renderable

        rendered = _render(
            _tool_request_renderable(
                {
                    "name": "read_file",
                    "args": {"path": "src/app.py", "api_key": "secret-value"},
                }
            ),
            80,
        )
        assert "[Tool Request] read_file" in rendered
        assert "api_key" in rendered
        assert "[REDACTED]" in rendered
        assert "secret-value" not in rendered

    def startup_summary() -> None:
        from ui.startup import startup_section, welcome_panel

        pairs = (
            ("Config file", "/home/example/private_config.conf"),
            ("RAG documents", "not configured"),
            ("RAG index", "/home/example/.private_agent/rag_index"),
            ("Skills", "/home/example/skills"),
        )
        for width in (40, 80, 120):
            rendered = _render(startup_section("Configuration", pairs), width)
            assert "Configuration" in rendered, f"missing rule title at {width}"
            for label, _value in pairs:
                assert label in rendered, f"width {width} dropped {label}"
            assert "\u2026" not in rendered, f"width {width} truncated a value"
            overlong = [line for line in rendered.splitlines() if len(line) > width]
            assert not overlong, f"width {width} produced {overlong[:1]}"
            welcome = _render(
                welcome_panel("test-model", "/home/example/workspace"), width
            )
            assert "test-model" in welcome, f"welcome lost the model at {width}"
            assert "Workspace" in welcome, f"welcome lost the workspace at {width}"

    def status_panel_render() -> None:
        from ui.status_view import StatusSection, status_panel

        panel = status_panel(
            "Session Status",
            (
                StatusSection(
                    "Session",
                    (
                        ("Provider kind", "Local"),
                        ("Model", "test-model"),
                        ("Workspace", "/home/example/workspace"),
                    ),
                    ("Setting", "Value"),
                ),
                StatusSection(
                    "Context",
                    (("Window", "4096 tokens"), ("Used last turn", "512 tokens")),
                    ("Measure", "Value"),
                ),
            ),
        )
        for width in (40, 80, 120):
            rendered = _render(panel, width)
            for expected in (
                "Session Status",
                "Provider kind",
                "test-model",
                "Context",
            ):
                assert expected in rendered, f"width {width} lost {expected}"
            overlong = [line for line in rendered.splitlines() if len(line) > width]
            assert not overlong, f"width {width} produced {overlong[:1]}"

    def context_bars() -> None:
        from agent.context.context_telemetry import build_context_telemetry
        from ui.context_view import context_report_panel

        telemetry = build_context_telemetry(
            profile="chat",
            total_tokens=4096,
            budgets={"system": 400, "history": 200},
            sources={"system": "s " * 50, "history": "h " * 400},
            requested={"system": 500, "history": 400},
        )
        for width in (60, 80, 120):
            rendered = _render(context_report_panel(telemetry), width)
            assert "Context usage" in rendered, f"no title at width {width}"
            for expected in ("history", "system", "total", "overflow"):
                assert expected in rendered, f"width {width} lost {expected}"
            overlong = [line for line in rendered.splitlines() if len(line) > width]
            assert not overlong, f"width {width} produced {overlong[:1]}"

    def tool_result_footer() -> None:
        from agent.tool_display import TOOL_RESULT_PREVIEW_CHARS, _tool_result_panel

        long_body = "line of output\n" * (TOOL_RESULT_PREVIEW_CHARS // 5)
        for width in (60, 80, 120):
            rendered = _render(_tool_result_panel("read_file", long_body), width)
            assert "Tool output: read_file" in rendered
            assert "lines \u00b7 preview of" in rendered
            assert "/expand" in rendered
            overlong = [line for line in rendered.splitlines() if len(line) > width]
            assert not overlong, f"width {width} produced {overlong[:1]}"
        short = _render(_tool_result_panel("read_file", "short"), 80)
        assert "/expand" not in short

    def markdown_stream() -> None:
        from ui.markdown_view import MarkdownStream, print_markdown

        buffer = io.StringIO()
        plain = Console(file=buffer, width=80, no_color=True)
        print_markdown(plain, "```python\ndef answer():\n    return 42\n```")
        rendered = buffer.getvalue()
        assert "def answer()" in rendered, "complete reply was not rendered"
        assert "```" not in rendered, "fence leaked into a complete reply"

        stream_buffer = io.StringIO()
        stream = MarkdownStream(
            Console(file=stream_buffer, width=80, no_color=True), refresh_per_second=8
        )
        for chunk in ("```pyth", "on\ndef ans", "wer():\n    return 42\n", "```"):
            stream.update(chunk)
        assert stream.renders == 1, f"burst parsed {stream.renders} times"
        stream.stop()
        streamed = stream_buffer.getvalue()
        assert "def answer()" in streamed, "streamed reply lost text"
        assert "```" not in streamed, "fence leaked from the streamed reply"

    def markup_escapes() -> None:
        from ui.markup import assistant_header, plan_line

        hostile = "see [bold]b[/bold] and [/] plus [not-a-style]"
        rendered = _render(plan_line(hostile), 80)
        assert "[Plan]" in rendered, "plan chrome label was lost"
        assert "[not-a-style]" in rendered, "hostile markup was consumed"
        header = _render(assistant_header(hostile), 120)
        assert "AI (see [bold]b[/bold]" in header, "model name was escaped wrongly"

    def failure_panel_render() -> None:
        from ui.failure_panel import model_failure_panel

        rendered = _render(
            model_failure_panel(
                "The request did not complete.",
                reference_id="deadbeef",
                model_name="test-model",
                error_type="RuntimeError",
                hints=("`/retry` resends the previous request.",),
            ),
            80,
        )
        for expected in ("deadbeef", "test-model", "RuntimeError", "/retry"):
            assert expected in rendered, expected

    def transcript() -> None:
        chat = ChatTranscript(console=target)
        chat.add_message("user", "hello", echo=True)
        chat.add_message("assistant", "hi there", markdown=False, echo=True)
        chat.stream_chunk("assistant", "streamed", end="", markdown=False)

    def turn() -> None:
        ui = SessionUI(console=target)
        ui.bind(model="m", permission="auto", output_tokens=10)
        ui.set_context(2, 10)
        report = ui.turn_started("hi")
        ui.turn_finished(report)

    def status_bar() -> None:
        ui = SessionUI(console=target)
        ui.bind(model="m", permission="auto", output_tokens=10)
        ui.set_context(2, 10)
        ui._footer.set_busy("Processing", "processing")
        ui._footer.clear_busy()

    for name, fn in (
        ("message_levels", message_levels),
        ("ribbon", ribbon),
        ("ribbon_spans", ribbon_spans),
        ("help_tree", help_tree_widths),
        ("tool_request", tool_request_panel),
        ("failure_panel", failure_panel_render),
        ("startup_summary", startup_summary),
        ("status_panel", status_panel_render),
        ("context_bars", context_bars),
        ("tool_result_footer", tool_result_footer),
        ("markdown_stream", markdown_stream),
        ("markup_escapes", markup_escapes),
        ("colour_depths", colour_depths),
        ("accessible", accessible),
        ("transcript", transcript),
        ("turn", turn),
        ("status_bar", status_bar),
        ("theme_contrast", lambda: theme_contrast(target)),
    ):
        record(name, fn)

    if failures:
        target.print("[error][UI check] FAILURES:[/error]")
        for failure in failures:
            target.print(f"  - {failure}")
        return 1
    target.print(
        "[success][UI check] All UI components rendered successfully.[/success]"
    )
    return 0


def main() -> int:
    """Run the self-check for ``python scripts/ui_check.py``."""
    return run_ui_check()


if __name__ == "__main__":  # pragma: no cover - exercised via runpy in tests
    raise SystemExit(main())


__all__ = ["main", "run_ui_check"]
