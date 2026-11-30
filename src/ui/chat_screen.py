"""Full-screen production chat surface.

The interactive session owns one ``ChatScreenUI``.  While the user is editing,
a ``prompt_toolkit`` application renders the conversation, the native input
buffer and the ribbon in one full-screen layout, so completion, history and
the visible cursor all live inside the pane.  While a turn is running the same
model is painted by a Rich ``Live`` region; console output is redirected into
the transcript instead of being printed behind the screen.

The Rich console path remains the fallback for non-TTY runs and for tests that
only need to inspect ``render()``.
"""

from __future__ import annotations

import asyncio
import contextlib
import shutil
import sys
import time
from collections import deque
from collections.abc import Awaitable, Callable, Mapping
from io import StringIO
from pathlib import Path
from typing import Any

from rich.console import Console, Group, RenderableType
from rich.layout import Layout
from rich.live import Live
from rich.markdown import Markdown
from rich.markup import MarkupError, escape
from rich.panel import Panel
from rich.rule import Rule
from rich.text import Text
from rich.tree import Tree

from .console import resolve_style
from .markdown_view import markdown_renderable
from .startup import capability_icons
from .state import StatusState
from .transcript_model import TranscriptModel

_ACTIVE_SCREEN: ChatScreenUI | None = None


def terminal_capable() -> bool:
    """Return whether the full-screen surface can drive this terminal."""
    try:
        return bool(sys.stdin.isatty() and sys.stdout.isatty())
    except (AttributeError, ValueError):
        return False


def active_chat_screen() -> ChatScreenUI | None:
    """Return the screen currently owning interactive output, if any."""
    return _ACTIVE_SCREEN


def capture_console_print(console: Any, *args: Any, **kwargs: Any) -> bool:
    """Route a shared-console print into the live transcript.

    Returns ``True`` when the print was handled.  The screen only claims the
    shared console while it is started, so non-interactive runs and the screen's
    own temporary render consoles keep their normal behavior.
    """
    screen = _ACTIVE_SCREEN
    if (
        screen is None
        or screen.console is not console
        or not screen._started
        or not screen._capture_console
    ):
        return False
    if not args:
        screen.append(Text(""))
        return True
    renderables = [
        _console_arg_to_renderable(arg, kwargs) for arg in args if arg is not None
    ]
    if not renderables:
        return True
    screen.append(renderables[0] if len(renderables) == 1 else Group(*renderables))
    return True


def _console_arg_to_renderable(value: Any, kwargs: Mapping[str, Any]) -> Any:
    if not isinstance(value, str):
        return value
    style = kwargs.get("style")
    if kwargs.get("markup", True):
        try:
            return Text.from_markup(value, style=style)
        except MarkupError:
            pass
    return Text(value, style=style)


def _renderable_to_ansi(console: Any, renderable: Any, width: int) -> str:
    """Render a Rich block to ANSI text for prompt_toolkit."""
    buffer = StringIO()
    target = Console(
        file=buffer,
        width=max(20, width),
        height=max(1, console.size.height),
        force_terminal=True,
        color_system="truecolor",
        no_color=bool(getattr(console, "no_color", False)),
        highlight=False,
        soft_wrap=False,
    )
    with contextlib.suppress(Exception):  # noqa: BLE001 - theme is optional
        target.push_theme(console.get_theme())
    with contextlib.suppress(Exception):  # noqa: BLE001 - rendering is best effort
        target.print(renderable)
    return buffer.getvalue().rstrip("\n")


class ChatScreenUI:
    """Conversation, live input and ribbon in one full-screen layout."""

    def __init__(
        self,
        console: Any,
        state_provider: Callable[[], StatusState] | None = None,
        *,
        history_limit: int = 200,
        banner: RenderableType | None = None,
        workspace_root: Path | None = None,
        skills: Mapping[str, Any] | None = None,
        input_history: Any = None,
        completer: Any = None,
        prompt_reader: Callable[[], Awaitable[str]] | None = None,
        prompt_marker: str = "\x1b]1337;pa-prompt\x07",
    ) -> None:
        self.console = console
        self._state_provider = state_provider
        self.transcript = TranscriptModel(history_limit)
        self.history: deque[RenderableType] = self.transcript.blocks
        self.input_buffer = ""
        self.prompt_active = True
        self._processing = False
        self.scroll_offset = 0
        self._last_max_offset = 0
        self._height_cache: dict[tuple[int, int], int] = {}
        self._cached_width = 0
        self._live: Live | None = None
        self._started = False
        self._paused = False
        self._last_size: tuple[int, int] | None = None
        self._last_stream_refresh = 0.0
        self._streaming_model = ""
        self._last_assistant_text = ""
        self._last_assistant_renderable: RenderableType | None = None
        self._app: Any = None
        self._buffer: Any = None
        self._prompt_reader = prompt_reader
        self._prompt_marker = prompt_marker
        self._capture_console = True
        self._console_prompt_depth = 0
        self._capture_before_prompt = True
        self._banner = banner
        self._workspace_root = Path(workspace_root) if workspace_root else None
        self._skills = skills or {}
        self._completer = completer
        self._input_history = input_history
        if banner is None and self._workspace_root is not None:
            state = self._state()
            model = str(state.model or "")
            provider = str(state.provider or state.provider_mode or "")
            banner = Group(
                Text("Private Agent", style="bold"),
                Text(f"Model: {model}" + (f" · {provider}" if provider else "")),
                Text(f"Workspace: {self._workspace_root}"),
                Text("Type /help for commands.", style=resolve_style("muted")),
            )
        if banner is not None:
            self.history.append(banner)

    # ------------------------------------------------------------------
    # Transcript
    # ------------------------------------------------------------------

    def _state(self) -> StatusState:
        if self._state_provider is not None:
            with contextlib.suppress(Exception):  # noqa: BLE001 - best effort
                return self._state_provider()
        return StatusState()

    def append(self, item: RenderableType) -> None:
        """Append one conversation block."""
        self.transcript.append_renderable(item)
        self._last_max_offset = max(0, len(self.history) - 1)
        self.refresh()

    def add_user(self, text: str) -> None:
        """Append a user turn without interpreting its text as markup."""
        self._last_assistant_text = ""
        self._last_assistant_renderable = None
        line = Text()
        line.append("User: ", style=resolve_style("history.user"))
        line.append(text)
        self.append(line)

    def add_assistant(self, text: str) -> None:
        """Append an assistant reply as sanitised Markdown."""
        self.append(self.assistant_renderable(text))

    def assistant_renderable(self, text: str, model: str = "") -> RenderableType:
        header = Text("AI:", style=resolve_style("history.assistant"))
        if model:
            header.append(f" ({model})", style=resolve_style("muted"))
        return Group(header, markdown_renderable(text))

    def add_transcript_message(
        self, role: str, content: str, *, markdown: bool = False
    ) -> None:
        """Append a message from ``ChatTranscript``'s optional sink."""
        if str(role).lower() in {"user", "you"}:
            self.add_user(content)
        elif markdown:
            self.add_assistant(content)
        else:
            self.append(Text(f"AI: {content}"))

    def stream_transcript_chunk(
        self, role: str, chunk: str, *, markdown: bool = True
    ) -> None:
        """Append a chunk from ``ChatTranscript``'s optional sink."""
        if str(role).lower() in {"user", "you"}:
            self.append(Text(f"User: {chunk}"))
        elif markdown:
            self.set_streaming(markdown_renderable(chunk), content=chunk)
        else:
            self.append(Text(chunk))

    def begin_assistant_stream(self, model: str = "") -> None:
        self._streaming_model = model
        self.set_streaming(self.assistant_renderable("", model), content="", force=True)

    def set_streaming_text(self, text: str) -> None:
        self.set_streaming(
            self.assistant_renderable(text, self._streaming_model), content=text
        )

    @property
    def streamed_assistant(self) -> bool:
        """Whether the current turn already committed streamed assistant text."""
        return bool(self._last_assistant_text)

    @property
    def streaming_renderable(self) -> RenderableType | None:
        """Return the one in-progress block owned by the transcript model."""
        block = self.transcript.streaming
        return block.renderable if block is not None else None

    def commit_assistant_stream(self) -> None:
        """Move the completed stream into the transcript as one final block."""
        block = self.transcript.streaming
        text = block.content if block is not None else ""
        if text:
            renderable = self.assistant_renderable(text, self._streaming_model)
            self.history.append(renderable)
            self._last_assistant_renderable = renderable
            self._last_assistant_text = text
        self.set_streaming(None, force=True)
        self.refresh()

    def finalize_assistant(self, text: str) -> None:
        """Ensure the final response is visible without duplicating a stream."""
        if not text:
            return
        streamed = self._last_assistant_text
        if not streamed:
            self.add_assistant(text)
        elif streamed != text:
            if text.startswith(streamed):
                self._replace_last_assistant(text)
            else:
                self.add_assistant(text)

    def _replace_last_assistant(self, text: str) -> None:
        if self.history and self.history[-1] is self._last_assistant_renderable:
            renderable = self.assistant_renderable(text, self._streaming_model)
            self.history[-1] = renderable
            self._last_assistant_renderable = renderable
        else:
            # Tool output or another block is now last; append the complete
            # response rather than overwriting that block.
            renderable = self.assistant_renderable(text, self._streaming_model)
            self.history.append(renderable)
            self._last_assistant_renderable = renderable
        self._last_assistant_text = text
        self.refresh()

    def reset(self) -> None:
        """Clear the rendered history and any scroll state."""
        self.transcript.clear()
        self._last_assistant_text = ""
        self._last_assistant_renderable = None
        self._height_cache.clear()
        self.scroll_offset = 0
        self._last_max_offset = 0
        self.refresh()

    def reset_with_banner(self, banner: RenderableType | None = None) -> None:
        """Clear the transcript, then restore the session banner if present."""
        self._height_cache.clear()
        self.scroll_offset = 0
        self._last_assistant_text = ""
        self._last_assistant_renderable = None
        selected = banner if banner is not None else self._banner
        self.transcript.clear_with_banner(selected)
        self._last_max_offset = max(0, len(self.history) - 1)
        self.refresh()

    # ------------------------------------------------------------------
    # Scrolling
    # ------------------------------------------------------------------

    def _rendered_height(self, renderable: RenderableType, width: int) -> int:
        probe = Console(
            width=width,
            file=StringIO(),
            color_system=None,
            force_terminal=False,
        )
        with probe.capture() as capture:
            probe.print(renderable)
        return len(capture.get().splitlines())

    def _pane_height(self) -> int:
        width = self.console.size.width
        ribbon_height = self._rendered_height(
            self._render_ribbon(self._ribbon_lines(width)), width
        )
        # Conversation + 3-row input frame + ribbon must fill the terminal.
        return max(self.console.size.height - 3 - ribbon_height, 3)

    def _estimate_lines(self, item: RenderableType, effective_width: int) -> int:
        key = (id(item), effective_width)
        cached = self._height_cache.get(key)
        if cached is not None:
            return cached

        if isinstance(item, Text):
            lines = item.plain.splitlines() or [""]
            estimate = sum(
                max(1, (len(line) + effective_width - 1) // effective_width)
                for line in lines
            )
        elif isinstance(item, Rule):
            estimate = 1
        elif isinstance(item, Tree):
            estimate = 5
        elif isinstance(item, Group):
            estimate = sum(
                self._estimate_lines(child, effective_width)
                for child in item.renderables
            )
        elif isinstance(item, Markdown):
            raw = getattr(item, "markup", "")
            lines = raw.splitlines() or [" "]
            estimate = max(
                3,
                sum(
                    max(1, (len(line) + effective_width - 1) // effective_width)
                    for line in lines
                )
                + 1,
            )
        else:
            # Tables, panels and other rich blocks have no safe fixed height.
            # Guessing four lines undercounted the ready banner and tool
            # panels, so a reflow selected more blocks than the pane could
            # show and clipped the newest transcript entries.
            estimate = max(1, self._rendered_height(item, effective_width))

        self._height_cache[key] = estimate
        return estimate

    def scroll_by(self, delta: int) -> None:
        """Move the conversation view by ``delta`` blocks."""
        max_offset = max(self._last_max_offset, len(self.history) - 1)
        self.scroll_offset = max(0, min(max_offset, self.scroll_offset + delta))
        self.refresh()

    def scroll_to_top(self) -> None:
        """Scroll to the oldest block."""
        self.scroll_offset = max(self._last_max_offset, len(self.history) - 1)
        self.refresh()

    def scroll_to_bottom(self) -> None:
        """Return to the live tail."""
        self.scroll_offset = 0
        self.refresh()

    def _compute_visible_items(
        self, items: list[RenderableType], pane_h: int, pane_w: int
    ) -> tuple[list[RenderableType], int, int]:
        total = len(items)
        if total == 0:
            return [], 0, 0

        effective_width = max(pane_w - 4, 20)
        if effective_width != self._cached_width:
            self._height_cache.clear()
            self._cached_width = effective_width

        available_lines = max(4, pane_h - 2)
        max_offset = max(0, total - 1)
        self._last_max_offset = max_offset
        if self.scroll_offset > max_offset:
            self.scroll_offset = max_offset

        end_index = total - self.scroll_offset
        used_lines = 0
        start_index = end_index
        while start_index > 0:
            height = self._estimate_lines(items[start_index - 1], effective_width)
            if used_lines + height > available_lines and start_index < end_index:
                break
            used_lines += height
            start_index -= 1

        return items[start_index:end_index], start_index, end_index

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------

    def _render_chat_pane(self, *, fill_height: bool = False) -> Panel:
        pane_h = self._pane_height()
        pane_w = max(self.console.size.width - 2, 24)

        items: list[RenderableType] = list(self.history)
        if self.streaming_renderable is not None and self.scroll_offset == 0:
            items.append(self.streaming_renderable)

        visible, start_index, end_index = self._compute_visible_items(
            items, pane_h, pane_w
        )
        total = len(items)

        if self.scroll_offset > 0:
            subtitle = Text(
                f"Scrolled +{self.scroll_offset} block(s) "
                f"({start_index + 1}-{end_index}/{total}) · "
                "PgDn or Shift+↓ for live tail",
                style=resolve_style("border.warning"),
            )
            border = resolve_style("border.warning")
        else:
            subtitle = Text(
                f"Auto-scroll active · History: {total} block(s) · "
                "PgUp/PgDn or Shift+↑/↓",
                style=resolve_style("muted"),
            )
            border = resolve_style("border")

        return Panel(
            Group(*visible),
            title=Text("Conversation", style="bold"),
            subtitle=subtitle,
            border_style=border,
            padding=(0, 1),
            height=pane_h if fill_height else None,
        )

    def _render_input_pane(self) -> Panel:
        if self.prompt_active and not self._processing:
            content = Text.assemble(
                ("You › ", resolve_style("input.prompt")),
                (self.input_buffer, resolve_style("input.text")),
                ("█", resolve_style("input.cursor")),
            )
            border = resolve_style("border.info")
        else:
            content = Text(
                "Model is responding...", style=resolve_style("input.waiting")
            )
            border = resolve_style("muted")
        return Panel(content, border_style=border, padding=(0, 1))

    @staticmethod
    def _ribbon_fits(value: str, width: int) -> bool:
        """Return whether a markup line fits without wrapping."""
        return Text.from_markup(value).cell_len <= width

    def _ribbon_lines(self, width: int) -> list[str]:
        """Pack ribbon groups into as many lines as the terminal needs.

        Rich clips a fixed-height panel silently, so the old three-row body
        lost the whole context group below 100 columns. The layout now sizes
        the ribbon from these measured rows instead of assuming a height.
        """
        state = self._state()
        busy = self._processing or state.processing
        suffix = "busy" if busy else "ready"

        val = resolve_style(f"ribbon.val.{suffix}")
        accent = resolve_style(f"ribbon.accent.{suffix}")
        group = resolve_style(f"ribbon.group.{suffix}")

        model = escape(str(state.model or ""))
        provider = escape(str(state.provider or state.provider_mode or ""))
        provider_model = f"{provider}/{model}" if provider else model
        mode = escape(str(state.mode))
        thinking = "ON" if state.thinking_enabled else "OFF"
        effort = escape(str(state.thinking_effort))
        permission = escape(str(state.permission_mode))
        tools_used = state.tools_used
        background = state.background_processes
        net_icon = "🌐" if state.internet_online else "📴"
        net_perm = "allow" if state.internet_allowed else "block"
        ctx_used = state.context_tokens
        ctx_max = state.context_maximum
        ctx_pct = int(state.percent())
        workspace = "on" if state.workspace_enabled else "off"
        rag = "on" if state.rag_enabled else "off"
        skills = state.skills_count
        caps = capability_icons(state.capabilities)
        run_badge = escape(f"[{'⏳ busy' if busy else '● ready'}]")

        model_parts = [
            f"[{group}][Model & Mode][/{group}] [{accent}]{provider_model}[/{accent}]",
            f"Mode:[{val}]{mode}[/{val}]",
            f"🧠Think:[{val}]{thinking}({effort})[/{val}]",
        ]
        safety_parts = [
            f"[{group}][Safety & Execution][/{group}] "
            f"🔐Perm:[{val}]{permission}[/{val}]",
            f"🧰Tools:[{val}]{tools_used}[/{val}]",
            f"⚙️BG:[{val}]{background}[/{val}]",
            f"{net_icon}Net:[{val}]{net_perm}[/{val}]",
        ]
        context_parts = [
            f"[{group}][Context & Caps][/{group}] "
            f"📊Ctx:[{val}]{ctx_used}/{ctx_max} ({ctx_pct}%)[/{val}]",
            f"📁WS:[{val}]{workspace}[/{val}]",
            f"🔎RAG:[{val}]{rag}[/{val}]",
            f"📚Skills:[{val}]{skills}[/{val}]",
            f"Caps:{caps} · [{accent}]{run_badge}[/{accent}]",
        ]

        # Panel padding and borders consume four columns.
        available = max(width - 4, 20)
        rows: list[str] = []

        top = f"{' · '.join(model_parts)}   │   {' · '.join(safety_parts)}"
        if width >= 160 and self._ribbon_fits(top, available):
            rows.append(top)
        else:
            rows.extend(self._pack_ribbon(model_parts, available, indent=15))
            rows.extend(self._pack_ribbon(safety_parts, available, indent=21))
        rows.extend(self._pack_ribbon(context_parts, available, indent=17))
        return rows

    def _pack_ribbon(
        self,
        parts: list[str],
        width: int,
        *,
        indent: int,
    ) -> list[str]:
        """Join ribbon parts, preferring a full spaced separator."""
        continuation = " " * indent
        lines: list[str] = []
        current = parts[0]
        for part in parts[1:]:
            candidate = f"{current} · {part}"
            if self._ribbon_fits(candidate, width):
                current = candidate
                continue
            # One space is still readable; running words together is not.
            tight = f"{current} ·{part}"
            if self._ribbon_fits(tight, width):
                current = tight
                continue
            lines.append(current)
            current = f"{continuation}{part}"
        lines.append(current)
        return lines

    def _ribbon_height(self, rows: list[str], width: int) -> int:
        """Count wrapped content rows, so a long unbroken value cannot clip."""
        available = max(width - 4, 20)
        content = sum(
            max(1, len(Text.from_markup(row).wrap(self.console, available)))
            for row in rows
        )
        return content + 2

    def _render_ribbon(self, rows: list[str] | None = None) -> Panel:
        if rows is None:
            rows = self._ribbon_lines(self.console.size.width)
        state = self._state()
        busy = self._processing or state.processing
        suffix = "busy" if busy else "ready"

        return Panel(
            Text.from_markup("\n".join(rows)),
            title=Text("Live Status Ribbon", style=resolve_style("muted")),
            style=resolve_style(f"ribbon.bg.{suffix}"),
            border_style=resolve_style(f"border.ribbon.{suffix}"),
            padding=(0, 1),
        )

    def render(self) -> Layout:
        """Build the three-pane screen without entering it."""
        width = self.console.size.width
        ribbon_rows = self._ribbon_lines(width)
        layout = Layout()
        layout.split_column(
            Layout(self._render_chat_pane(), name="chat", ratio=1),
            Layout(self._render_input_pane(), name="input", size=3),
            Layout(
                self._render_ribbon(ribbon_rows),
                name="ribbon",
                size=self._ribbon_height(ribbon_rows, width),
            ),
        )
        return layout

    def show(self) -> None:
        """Render the full screen once; retained for tests and fallbacks."""
        self._last_size = (self.console.size.width, self.console.size.height)
        self.console.print(self.render())

    def resize(self) -> None:
        """Repaint the layout at the terminal's current size."""
        size = (self.console.size.width, self.console.size.height)
        if size == self._last_size:
            return
        self._last_size = size
        if self._live is not None:
            self._live.update(self.render())
        elif self._app is not None:
            with contextlib.suppress(Exception):  # noqa: BLE001 - best effort
                self._app.invalidate()
        else:
            self.console.clear()
            self.console.print(self.render())

    def set_streaming(
        self,
        item: RenderableType | None,
        *,
        content: str = "",
        force: bool = False,
    ) -> None:
        """Show or clear the in-progress assistant block."""
        if item is None:
            self.transcript.clear_streaming()
        else:
            self.transcript.replace_streaming(item, content=content)
        now = time.monotonic()
        # Token streams are bursty; one repaint every ~15 fps is enough.
        if force or now - self._last_stream_refresh >= 1 / 15:
            self._last_stream_refresh = now
            self.refresh()

    def set_processing(self, active: bool) -> None:
        """Switch the input and ribbon between ready and busy states."""
        self._processing = bool(active)
        self.refresh()

    def refresh(self) -> None:
        if self._live is not None:
            self._live.update(self.render())
        elif self._app is not None:
            with contextlib.suppress(Exception):  # noqa: BLE001 - best effort
                self._app.invalidate()

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def start(self) -> None:
        """Enter the persistent live surface."""
        global _ACTIVE_SCREEN
        if self._started:
            return
        self._started = True
        _ACTIVE_SCREEN = self
        self._paused = False
        self._start_live()

    def _start_live(self) -> None:
        if self._live is not None or not self._started:
            return
        self._live = Live(
            self.render(),
            console=self.console,
            screen=True,
            refresh_per_second=15,
        )
        self._live.start()

    @contextlib.contextmanager
    def console_prompt(self):
        """Suspend the live screen and transcript capture for a console prompt.

        Rich prompts and diagnostics printed while the screen is active belong
        on the real terminal, not in a transcript the user cannot see yet.
        Nesting matters: a doctor flow may prompt while the whole command is
        already suspended, and the inner prompt must not resume the screen.
        """
        self._console_prompt_depth += 1
        if self._console_prompt_depth == 1:
            self._capture_before_prompt = self._capture_console
            self._capture_console = False
            self.pause_live()
        try:
            yield
        finally:
            self._console_prompt_depth -= 1
            if self._console_prompt_depth == 0:
                self._capture_console = self._capture_before_prompt
                self.resume_live()

    def pause_live(self) -> None:
        """Leave the alternate screen while a blocking console prompt is shown."""
        if self._live is None:
            return
        with contextlib.suppress(Exception):  # noqa: BLE001 - best effort
            self._live.stop()
        self._live = None
        self._paused = True

    def resume_live(self) -> None:
        """Restore the live screen after a blocking prompt."""
        if self._started and self._paused:
            self._paused = False
            self._start_live()

    def stop(self) -> None:
        """Leave the alternate screen and restore the previous terminal."""
        global _ACTIVE_SCREEN
        if self._app is not None:
            with contextlib.suppress(Exception):  # noqa: BLE001 - best effort
                self._app.exit()
        self._app = None
        if self._live is not None:
            with contextlib.suppress(Exception):  # noqa: BLE001 - best effort
                self._live.stop()
            self._live = None
        self._started = False
        self._paused = False
        if _ACTIVE_SCREEN is self:
            _ACTIVE_SCREEN = None

    # ------------------------------------------------------------------
    # Input
    # ------------------------------------------------------------------

    async def read_line(self) -> str:
        """Read one line through the in-pane editor.

        The application is created per line so the buffer is always bound to
        the current screen and history.  It owns the alternate screen only
        while editing; the persistent live frame is restored after submission
        and around any blocking console prompt during the turn.
        """
        if not self._started:
            self.start()
        self.input_buffer = ""
        self.prompt_active = True
        self.scroll_offset = 0
        self.set_processing(False)
        self.refresh()
        self.pause_live()
        try:
            if sys.stdout.isatty():
                with contextlib.suppress(Exception):  # noqa: BLE001 - marker is best effort
                    sys.stdout.write(self._prompt_marker)
                    sys.stdout.flush()
            if self._prompt_reader is not None:
                return (await self._prompt_reader()).strip()
            if not (sys.stdin.isatty() and sys.stdout.isatty()):
                return self.console.input("User: ", markup=False).strip()
            return (await self._read_line_prompt_toolkit()).strip()
        finally:
            self.prompt_active = False
            self.input_buffer = ""
            self.scroll_offset = 0
            self._resume_after_input()

    def _resume_after_input(self) -> None:
        self._paused = True
        self.resume_live()
        self.refresh()

    async def _read_line_prompt_toolkit(self) -> str:
        """Run the prompt_toolkit editor for one line."""
        from prompt_toolkit.application import Application, create_app_session
        from prompt_toolkit.buffer import Buffer
        from prompt_toolkit.history import InMemoryHistory
        from prompt_toolkit.input import create_input
        from prompt_toolkit.key_binding import KeyBindings
        from prompt_toolkit.layout import Dimension, HSplit, Window
        from prompt_toolkit.layout import Layout as PTLayout
        from prompt_toolkit.layout.controls import BufferControl, FormattedTextControl
        from prompt_toolkit.layout.processors import BeforeInput
        from prompt_toolkit.output import create_output
        from prompt_toolkit.styles import Style
        from prompt_toolkit.widgets import Frame

        from agent.interactive import AgentCompleter

        completer = self._completer
        if completer is None and self._workspace_root is not None:
            completer = AgentCompleter(self._workspace_root, self._skills)
        history = self._input_history or InMemoryHistory()
        self._input_history = history
        self._buffer = Buffer(
            completer=completer,
            complete_while_typing=True,
            enable_history_search=True,
            history=history,
            multiline=False,
            name="chat-input",
        )

        bindings = KeyBindings()

        @bindings.add("c-m")
        def _submit(event: Any) -> None:
            text = event.current_buffer.text
            if not text.strip():
                return
            event.current_buffer.append_to_history()
            event.app.exit(result=text)

        @bindings.add("c-c")
        def _interrupt(event: Any) -> None:
            if event.current_buffer.text:
                event.current_buffer.reset()
                return
            event.app.exit(exception=KeyboardInterrupt)

        @bindings.add("c-d")
        def _eof(event: Any) -> None:
            if event.current_buffer.text:
                event.current_buffer.delete()
                return
            event.app.exit(exception=EOFError)

        @bindings.add("pageup")
        def _page_up(event: Any) -> None:
            self.scroll_by(4)
            event.app.invalidate()

        @bindings.add("pagedown")
        def _page_down(event: Any) -> None:
            self.scroll_by(-4)
            event.app.invalidate()

        @bindings.add("s-up")
        def _scroll_up(event: Any) -> None:
            self.scroll_by(1)
            event.app.invalidate()

        @bindings.add("s-down")
        def _scroll_down(event: Any) -> None:
            self.scroll_by(-1)
            event.app.invalidate()

        def _chat_text() -> Any:
            from prompt_toolkit.formatted_text import ANSI

            self._sync_app_size()
            return ANSI(
                _renderable_to_ansi(
                    self.console,
                    self._render_chat_pane(fill_height=True),
                    self.console.size.width,
                )
            )

        def _ribbon_text() -> Any:
            from prompt_toolkit.formatted_text import ANSI

            self._sync_app_size()
            rows = self._ribbon_lines(self.console.size.width)
            return ANSI(
                _renderable_to_ansi(
                    self.console, self._render_ribbon(rows), self.console.size.width
                )
            )

        def _ribbon_rows() -> int:
            self._sync_app_size()
            rows = self._ribbon_lines(self.console.size.width)
            return self._ribbon_height(rows, self.console.size.width)

        chat_window = Window(
            FormattedTextControl(_chat_text, show_cursor=False),
            height=Dimension(weight=1),
            wrap_lines=False,
            dont_extend_height=False,
        )
        input_frame = Frame(
            Window(
                BufferControl(
                    buffer=self._buffer,
                    input_processors=[
                        BeforeInput("You › ", style="class:prompt"),
                    ],
                ),
                height=1,
            ),
            height=Dimension.exact(3),
        )
        ribbon_window = Window(
            FormattedTextControl(_ribbon_text, show_cursor=False),
            height=lambda: Dimension.exact(_ribbon_rows()),
            wrap_lines=False,
            dont_extend_height=True,
        )

        def _run_app() -> str:
            # Build the app inside its own thread and event loop.  Reusing the
            # runtime loop left the second prompt with a dead stdin reader; a
            # fresh app session per line keeps every prompt live.
            with create_app_session(
                input=create_input(always_prefer_tty=True),
                output=create_output(always_prefer_tty=True),
            ):
                app = Application(
                    layout=PTLayout(
                        HSplit([chat_window, input_frame.container, ribbon_window])
                    ),
                    key_bindings=bindings,
                    full_screen=True,
                    mouse_support=False,
                    refresh_interval=0.25,
                    style=Style.from_dict(
                        {
                            "prompt": "bold ansiwhite",
                            "frame.border": "ansicyan",
                        }
                    ),
                )
                self._app = app
                ready_sent = False

                def _mark_app_ready(*_args: object) -> None:
                    nonlocal ready_sent
                    if ready_sent:
                        return
                    ready_sent = True
                    with contextlib.suppress(Exception):  # noqa: BLE001 - best effort
                        sys.stdout.write("\x1b]1337;pa-app-ready\x07")
                        sys.stdout.flush()

                app.after_render += _mark_app_ready
                return app.run()

        try:
            return await asyncio.to_thread(_run_app)
        finally:
            self._app = None

    def _sync_app_size(self) -> None:
        with contextlib.suppress(Exception):  # noqa: BLE001 - app may be exiting
            if self._app is not None:
                size = self._app.output.get_size()
            else:
                size = shutil.get_terminal_size()
            # The Application renders its first frame from __init__, before
            # ``self._app`` exists.  Falling back to the PTY keeps that frame
            # from reusing the Rich Live surface's stale width.
            terminal = shutil.get_terminal_size(fallback=(size.columns, size.rows))
            self.console.size = (terminal.columns, terminal.lines)

    def __enter__(self) -> ChatScreenUI:
        self.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.stop()


def start_session_screen(
    session_ui: Any,
    *,
    console: Any,
    workspace_root: Any,
    skills: Any,
    input_history: Any,
    banner: Any = None,
) -> ChatScreenUI | None:
    """Create and start the persistent chat surface for an interactive TTY."""
    if not terminal_capable():
        return None
    screen = ChatScreenUI(
        console=console,
        state_provider=session_ui._current_state,
        workspace_root=workspace_root,
        skills=skills,
        input_history=input_history,
        banner=banner,
    )
    # The full-screen surface owns the ribbon; the footer's live region would
    # otherwise paint over the same rows.
    session_ui.suspend_status_bar()
    if hasattr(screen, "start"):
        screen.start()
    return screen


__all__ = [
    "ChatScreenUI",
    "active_chat_screen",
    "capture_console_print",
    "start_session_screen",
    "terminal_capable",
]
