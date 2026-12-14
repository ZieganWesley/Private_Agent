"""Full-screen production chat surface matching PROD_UI.ChatScreenUI.

The interactive session owns one ``ChatScreenUI`` with a single Rich ``Live``
alternate-screen surface.  Input is read directly inside the bottom input pane
using cbreak terminal I/O so there is never a dual alternate-screen handoff that
causes the chat window to disappear on submit or restart on Ctrl+C.

Non-TTY runs and tests with ``prompt_reader`` continue to work cleanly.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
import select
import shutil
import signal
import sys
import threading
import time
from collections import deque
from collections.abc import Awaitable, Callable, Iterator, Mapping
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
from rich.segment import Segment
from rich.text import Text
from rich.tree import Tree

from .completion import Suggestion
from .console import resolve_style
from .markdown_view import markdown_renderable
from .markup import sanitize_terminal_text
from .power_profile import POWER_MANAGER
from .startup import capability_icons, ready_header
from .state import StatusState
from .states import empty_state, loading_state
from .theme import ACCESSIBLE_ENV
from .transcript_model import TranscriptModel

_ACTIVE_SCREEN: ChatScreenUI | None = None

# Written once the in-pane reader holds stdin in cbreak mode: ``pa-app-ready``
# for the between-turns prompt and ``pa-live`` while a turn is running and the
# pane accepts steering input.  The old prompt_toolkit Application announced
# readiness from its after_render hook; the raw reader announces it itself so a
# PTY driver never races the canonical-to-cbreak switch.
INPUT_READY_MARKER = "\x1b]1337;pa-app-ready\x07"
LIVE_INPUT_MARKER = "\x1b]1337;pa-live\x07"


def _announce_input_ready(*, live: bool) -> None:
    """Tell a PTY driver that the pane's reader now accepts keystrokes."""
    if not _is_real_tty():
        return
    marker = LIVE_INPUT_MARKER if live else INPUT_READY_MARKER
    with contextlib.suppress(Exception):  # noqa: BLE001 - marker is best effort
        (sys.__stdout__ or sys.stdout).write(marker)
        (sys.__stdout__ or sys.stdout).flush()


def _is_real_tty() -> bool:
    """Check underlying stdio TTY status even while Rich Live wraps sys.stdout."""
    try:
        in_stream = sys.__stdin__ if sys.__stdin__ is not None else sys.stdin
        out_stream = sys.__stdout__ if sys.__stdout__ is not None else sys.stdout
        return bool(in_stream.isatty() and out_stream.isatty())
    except AttributeError, ValueError:
        return False


def terminal_capable() -> bool:
    """Return whether the full-screen surface can drive this terminal."""
    return _is_real_tty()


def active_chat_screen() -> ChatScreenUI | None:
    """Return the screen currently owning interactive output, if any."""
    return _ACTIVE_SCREEN


def capture_console_print(console: Any, *args: Any, **kwargs: Any) -> bool:
    """Route a shared-console print into the live transcript."""
    screen = _ACTIVE_SCREEN
    if (
        screen is None
        or screen.console is not console
        or not screen._started
        or not screen._capture_console
    ):
        return False
    from rich.control import Control
    from rich.live_render import LiveRender
    from rich.screen import Screen

    if any(isinstance(arg, (Control, LiveRender, Screen)) for arg in args):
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
    from rich.style import Style

    if not isinstance(style, (str, Style)):
        style = ""
    safe_value = sanitize_terminal_text(value)
    if kwargs.get("markup", True):
        try:
            return Text.from_markup(safe_value, style=style)
        except MarkupError:
            pass
    return Text(safe_value, style=style)


class _LineSliceRenderable:
    """Render an exact slice of pre-rendered Rich Segment lines."""

    def __init__(self, lines: list[list[Segment]]) -> None:
        self._lines = lines

    def __rich_console__(self, console: Console, options: Any) -> Any:
        for idx, line in enumerate(self._lines):
            yield from line
            if idx < len(self._lines) - 1:
                yield Segment.line()


_CSI_U_RE = re.compile(r"^\[(\d+)(?::\d*)?(?:;(\d+)(?::\d*)?)?u$")
_MODIFY_OTHER_KEYS_RE = re.compile(r"^\[27;(\d+);(\d+)~$")


def _write_tty_control(seq: str) -> None:
    """Best-effort write of terminal mode control sequences to stdout."""
    with contextlib.suppress(OSError, ValueError):
        out = sys.__stdout__ or sys.stdout
        out.write(seq)
        out.flush()


@contextlib.contextmanager
def _raw_terminal_input() -> Iterator[int | None]:
    """Put stdin into cbreak mode when attached to a TTY and restore on exit."""
    if not _is_real_tty():
        yield None
        return
    import termios
    import tty

    fd = sys.stdin.fileno()
    old_attrs = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        attrs = termios.tcgetattr(fd)
        attrs[3] &= ~termios.ISIG
        termios.tcsetattr(fd, termios.TCSANOW, attrs)
        # Enable bracketed paste and extended key reporting (xterm modifyOtherKeys
        # + Kitty keyboard disambiguation) so Ctrl+Shift+C / Ctrl+Shift+V are
        # distinguishable from Ctrl+C and never accidentally cancel the session.
        _write_tty_control("\x1b[?2004h\x1b[>4;2m\x1b[>1u")
        yield fd
    finally:
        _write_tty_control("\x1b[?2004l\x1b[>4;0m\x1b[<u")
        with contextlib.suppress(OSError):
            termios.tcsetattr(fd, termios.TCSADRAIN, old_attrs)


def _read_ansi_escape(fd: int, *, timeout: float = 0.03) -> str:
    """Read a complete CSI/SS3 escape sequence after ESC (0x1b).

    Returns an empty string when the following byte does not arrive within
    ``timeout``, so a lone Escape press is not swallowed by the next keystroke.
    """
    ready, _, _ = select.select([fd], [], [], timeout)
    if not ready:
        return ""
    first = os.read(fd, 1).decode("utf-8", errors="ignore")
    if first != "[":
        return first
    seq = ["["]
    while len(seq) < 24:
        ready, _, _ = select.select([fd], [], [], timeout)
        if not ready:
            break
        nxt = os.read(fd, 1).decode("utf-8", errors="ignore")
        if not nxt:
            break
        seq.append(nxt)
        if nxt == "~" or nxt.isalpha():
            break
    return "".join(seq)


def _classify_extended_key(seq: str) -> str | None:
    """Map Kitty CSI-u and xterm modifyOtherKeys sequences to actions.

    Returns ``"IGNORE"`` for copy/paste chords such as Ctrl+Shift+C and
    Ctrl+Shift+V so they never trigger ``KeyboardInterrupt`` or ``/stop``,
    ``"ESC"`` for an explicit Escape key, a single control/char byte for
    plain Ctrl+C / Ctrl+D / Ctrl+U / Enter / Tab / Backspace, or ``None``
    when ``seq`` is not an extended key sequence.
    """
    keycode: int
    mod: int
    match = _CSI_U_RE.match(seq)
    if match:
        keycode = int(match.group(1))
        mod = int(match.group(2)) if match.group(2) else 1
    else:
        match = _MODIFY_OTHER_KEYS_RE.match(seq)
        if not match:
            return None
        mod = int(match.group(1))
        keycode = int(match.group(2))

    bits = max(0, mod - 1)
    shift = bool(bits & 1)
    alt = bool(bits & 2)
    ctrl = bool(bits & 4)
    super_key = bool(bits & 8)

    if ctrl and shift and keycode in (67, 99, 86, 118):
        return "IGNORE"
    if ctrl and not shift and not alt and not super_key:
        if keycode in (67, 99):
            return "\x03"
        if keycode in (68, 100):
            return "\x04"
        if keycode in (85, 117):
            return "\x15"
        if keycode in (74, 106):
            return "\n"
    if bits == 0:
        if keycode == 13:
            return "\r"
        if keycode == 9:
            return "\t"
        if keycode in (127, 8):
            return "\x7f"
        if keycode == 27:
            return "ESC"
    return "IGNORE"


def _read_bracketed_paste(fd: int, *, timeout: float = 0.05) -> str:
    """Read pasted text after ``ESC[200~`` until ``ESC[201~`` or idle timeout."""
    buf: list[str] = []
    marker = "\x1b[201~"
    while len(buf) < 65536:
        ready, _, _ = select.select([fd], [], [], timeout)
        if not ready:
            break
        raw = os.read(fd, 1).decode("utf-8", errors="ignore")
        if not raw:
            break
        buf.append(raw)
        if len(buf) >= len(marker) and "".join(buf[-len(marker) :]) == marker:
            del buf[-len(marker) :]
            break
    pasted = "".join(buf).replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
    return "".join(ch for ch in pasted if ch.isprintable())


class ChatScreenUI:
    """Conversation, live input and ribbon in one persistent full-screen layout."""

    def __init__(
        self,
        console: Any,
        state_provider: Callable[[], StatusState] | None = None,
        *,
        history_limit: int = 250,
        banner: RenderableType | None = None,
        banner_font: str = "slant",
        workspace_root: Path | None = None,
        skills: Mapping[str, Any] | None = None,
        input_history: Any = None,
        completer: Any = None,
        prompt_reader: Callable[[], Awaitable[str]] | None = None,
        prompt_marker: str = "\x1b]1337;pa-prompt\x07",
    ) -> None:
        self.console = console
        self._state_provider = state_provider
        self.banner_font = banner_font
        self.transcript = TranscriptModel(history_limit)
        self.history: deque[RenderableType] = self.transcript.blocks
        self.input_buffer = ""
        self.prompt_active = False
        self._processing = False
        self.scroll_offset = 0
        self.line_scroll_offset = 0
        self._scroll_pinned_top = False
        self._last_max_offset = 0
        self._height_cache: dict[tuple[int, int], int] = {}
        self._line_cache: dict[tuple[int, int], list[list[Segment]]] = {}
        self._ribbon_height_cache: dict[int, int] = {}
        self._cached_width = 0
        self._live: Live | None = None
        self._started = False
        self._paused = False
        self._last_size: tuple[int, int] | None = None
        self._last_stream_refresh = 0.0
        self._streaming_model = ""
        self._last_assistant_text = ""
        self._last_assistant_renderable: RenderableType | None = None
        self._prompt_reader = prompt_reader
        self._prompt_marker = prompt_marker
        self._capture_console = True
        self._console_prompt_depth = 0
        self._capture_before_prompt = True
        self._workspace_root = Path(workspace_root) if workspace_root else None
        self._skills = skills or {}
        self._completer = completer
        self._input_history = input_history
        self._history_pos: int | None = None
        self._history_draft: str = ""
        self._suggestions: tuple[Suggestion, ...] = ()
        self._suggestion_index = 0
        self._live_input = False
        self._live_hint = ""
        # The streaming writer and the steering reader both repaint the Live
        # surface; one lock keeps their frames from interleaving.
        self._render_lock = threading.RLock()
        self._resize_pending = False
        self._prev_sigwinch: Any = None

        if banner is None and self._workspace_root is not None:
            banner = self._build_default_banner()
        self._banner = banner
        if banner is not None:
            self.history.append(banner)

    def _build_default_banner(self) -> RenderableType:
        """Build the mandatory PROD_UI ready header from current session state."""
        state = self._state()
        width = getattr(getattr(self.console, "size", None), "width", None)
        workspace = (
            str(self._workspace_root)
            if self._workspace_root is not None
            else ("enabled" if state.workspace_enabled else "disabled")
        )
        return ready_header(
            model=str(state.model or "unknown"),
            provider=str(state.provider or state.provider_mode or "Local"),
            permission=str(state.permission_mode or "auto"),
            isolation="Available — bubblewrap + prlimit",
            workspace=workspace,
            rag="enabled" if state.rag_enabled else "disabled",
            rag_active=bool(state.rag_enabled),
            rag_enabled=bool(state.rag_enabled),
            skills=int(state.skills_count or len(self._skills)),
            capabilities=dict(state.capabilities or {}),
            font=self.banner_font,
            width=width,
        )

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
        line.append(sanitize_terminal_text(text))
        self.append(line)

    def add_assistant(self, text: str) -> None:
        """Append an assistant reply as sanitised Markdown."""
        self.append(self.assistant_renderable(text))

    def assistant_renderable(self, text: str, model: str = "") -> RenderableType:
        header = Text("AI", style=resolve_style("history.assistant"))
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
            self.append(Text(f"AI: {sanitize_terminal_text(content)}"))

    def stream_transcript_chunk(
        self, role: str, chunk: str, *, markdown: bool = True
    ) -> None:
        """Append a chunk from ``ChatTranscript``'s optional sink."""
        if str(role).lower() in {"user", "you"}:
            self.append(Text(f"User: {sanitize_terminal_text(chunk)}"))
        elif markdown:
            self.set_streaming(markdown_renderable(chunk), content=chunk)
        else:
            self.append(Text(sanitize_terminal_text(chunk)))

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
        renderable = self.assistant_renderable(text, self._streaming_model)
        if self.history and self.history[-1] is self._last_assistant_renderable:
            self.history[-1] = renderable
        else:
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
        self._line_cache.clear()
        self.scroll_offset = 0
        self.line_scroll_offset = 0
        self._scroll_pinned_top = False
        self._last_max_offset = 0
        self.refresh()

    def reset_with_banner(self, banner: RenderableType | None = None) -> None:
        """Clear the transcript, then restore the session banner."""
        self._height_cache.clear()
        self._line_cache.clear()
        self.scroll_offset = 0
        self.line_scroll_offset = 0
        self._scroll_pinned_top = False
        self._last_assistant_text = ""
        self._last_assistant_renderable = None
        if banner is not None:
            selected = banner
        elif self._banner is not None:
            selected = self._banner
        else:
            selected = self._build_default_banner()
        self._banner = selected
        self.transcript.clear_with_banner(selected)
        self._last_max_offset = max(0, len(self.history) - 1)
        self.refresh()

    # ------------------------------------------------------------------
    # Scrolling & Sizing
    # ------------------------------------------------------------------

    def _sync_console_size(self) -> tuple[int, int]:
        from .console import console_size as _console_size

        width, height = _console_size(self.console)
        with contextlib.suppress(AttributeError, OSError, ValueError, TypeError):
            cols, rows = shutil.get_terminal_size(fallback=(width, height))
            if cols > 0 and rows > 0:
                with contextlib.suppress(
                    AttributeError, OSError, ValueError, TypeError
                ):
                    self.console.size = (cols, rows)
                return cols, rows
        return _console_size(self.console)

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
        width, height = self._sync_console_size()
        cached = self._ribbon_height_cache.get(width)
        if cached is None:
            cached = self._rendered_height(
                self._render_ribbon(self._ribbon_lines(width)), width
            )
            self._ribbon_height_cache[width] = cached
        return max(height - self._input_height() - cached, 6)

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
        elif isinstance(item, (Group, Markdown)):
            estimate = max(1, self._rendered_height(item, effective_width))
        else:
            estimate = max(1, self._rendered_height(item, effective_width))

        self._height_cache[key] = estimate
        return estimate

    def scroll_lines(self, delta: int) -> None:
        """Scroll smoothly by ``delta`` terminal lines (positive = up, negative = down)."""
        self.scroll_offset = 0
        self._scroll_pinned_top = False
        self.line_scroll_offset = max(0, self.line_scroll_offset + delta)
        self.refresh()

    def scroll_by(self, delta: int) -> None:
        """Move the conversation view by ``delta`` blocks."""
        max_offset = max(self._last_max_offset, len(self.history) - 1)
        self.line_scroll_offset = 0
        self._scroll_pinned_top = False
        self.scroll_offset = max(0, min(max_offset, self.scroll_offset + delta))
        self.refresh()

    def scroll_to_top(self) -> None:
        """Scroll to the oldest line/block."""
        self.scroll_offset = max(self._last_max_offset, len(self.history) - 1)
        self._scroll_pinned_top = True
        self.refresh()

    def scroll_to_bottom(self) -> None:
        """Return to the live tail."""
        self.scroll_offset = 0
        self.line_scroll_offset = 0
        self._scroll_pinned_top = False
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
            self._line_cache.clear()
            self._ribbon_height_cache.clear()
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

    def _block_lines(
        self, item: RenderableType, effective_width: int, *, cacheable: bool
    ) -> list[list[Segment]]:
        key = (id(item), effective_width)
        if cacheable:
            cached = self._line_cache.get(key)
            if cached is not None:
                return cached
        opts = self.console.options.update(width=effective_width, no_wrap=False)
        lines = self.console.render_lines(item, opts, pad=False, new_lines=False)
        if cacheable:
            if len(self._line_cache) > 512:
                self._line_cache.clear()
            self._line_cache[key] = lines
        return lines

    def _render_chat_pane(
        self, *, fill_height: bool = True, pane_h: int | None = None
    ) -> Any:
        if pane_h is None:
            pane_h = self._pane_height()
        from .console import console_size as _console_size

        pane_w = max(_console_size(self.console)[0] - 2, 24)
        effective_width = max(pane_w - 4, 20)
        available_lines = max(1, pane_h - 2)

        items: list[RenderableType] = list(self.history)
        streaming = self.streaming_renderable
        has_streaming = streaming is not None
        if streaming is not None:
            items.append(streaming)

        total = len(items)
        if total == 0 and not has_streaming:
            if self._processing:
                return loading_state("Loading response...")
            return empty_state("No messages yet.")
        if self.scroll_offset > 0 and not self._scroll_pinned_top:
            visible, start_index, end_index = self._compute_visible_items(
                items, pane_h, pane_w
            )
            rendered_lines: list[list[Segment]] = []
            for idx, block in enumerate(visible):
                is_streaming_block = has_streaming and (start_index + idx == total - 1)
                rendered_lines.extend(
                    self._block_lines(
                        block, effective_width, cacheable=not is_streaming_block
                    )
                )
            if len(rendered_lines) > available_lines:
                rendered_lines = rendered_lines[-available_lines:]
            subtitle = Text(
                f"Scrolled +{self.scroll_offset} block(s) "
                f"({start_index + 1}-{end_index}/{total}) · "
                "↓/PgDn/End or /bottom for live tail",
                style=resolve_style("border.warning"),
            )
            border = resolve_style("border.warning")
        else:
            if effective_width != self._cached_width:
                self._height_cache.clear()
                self._line_cache.clear()
                self._ribbon_height_cache.clear()
                self._cached_width = effective_width
            self._last_max_offset = max(0, total - 1)

            all_lines: list[list[Segment]] = []
            for idx, block in enumerate(items):
                is_streaming_block = has_streaming and (idx == total - 1)
                all_lines.extend(
                    self._block_lines(
                        block, effective_width, cacheable=not is_streaming_block
                    )
                )

            max_line_offset = max(0, len(all_lines) - available_lines)
            if self._scroll_pinned_top:
                self.line_scroll_offset = max_line_offset
                self.scroll_offset = 0
                self._scroll_pinned_top = False
            elif self.line_scroll_offset > max_line_offset:
                self.line_scroll_offset = max_line_offset

            end_line = len(all_lines) - self.line_scroll_offset
            start_line = max(0, end_line - available_lines)
            rendered_lines = all_lines[start_line:end_line]

            if self.line_scroll_offset > 0:
                subtitle = Text(
                    f"Scrolled +{self.line_scroll_offset} line(s) "
                    f"(lines {start_line + 1}-{end_line}/{len(all_lines)}) · "
                    "↓/PgDn/End or /bottom for live tail",
                    style=resolve_style("border.warning"),
                )
                border = resolve_style("border.warning")
            else:
                subtitle = Text(
                    f"Auto-scroll active · History: {total} block(s) "
                    f"({len(all_lines)} lines) · ↑/↓/PgUp/PgDn/Home/End",
                    style=resolve_style("muted"),
                )
                border = resolve_style("border")

        return Panel(
            _LineSliceRenderable(rendered_lines),
            title=Text("Conversation", style="bold"),
            subtitle=subtitle,
            border_style=border,
            padding=(0, 1),
            height=pane_h if fill_height else None,
        )

    def _input_height(self) -> int:
        """Grow the input pane so the hint line and completions stay visible."""
        return 3 + (1 if self._live_input else 0) + len(self._suggestions)

    def _render_input_pane(self) -> Panel:
        lines: list[Any] = []
        if self._live_input or not self._processing:
            # The input space stays visible and editable even before the next
            # prompt is read; during a run it is where steering is typed.
            lines.append(
                Text.assemble(
                    ("You › ", resolve_style("input.prompt")),
                    (self.input_buffer, resolve_style("input.text")),
                    (
                        "" if os.environ.get(ACCESSIBLE_ENV) else "█",
                        resolve_style("input.cursor"),
                    ),
                )
            )
            if self._live_input:
                lines.append(Text(self._live_hint, style=resolve_style("muted")))
            border = resolve_style("border.info")
        else:
            lines.append(
                Text("Model is responding...", style=resolve_style("input.waiting"))
            )
            border = resolve_style("muted")
        for index, suggestion in enumerate(self._suggestions):
            line = Text(
                "❯ " if index == self._suggestion_index else "  ",
                style=resolve_style("input.prompt"),
            )
            line.append(
                suggestion.display,
                style=(
                    "strike dim"
                    if getattr(suggestion, "disabled", False)
                    else resolve_style("value")
                ),
            )
            if suggestion.meta:
                line.append(f"  {suggestion.meta}", style=resolve_style("muted"))
            lines.append(line)
        content = lines[0] if len(lines) == 1 else Group(*lines)
        return Panel(content, border_style=border, padding=(0, 1))

    @staticmethod
    def _ribbon_fits(value: str, width: int) -> bool:
        """Return whether a markup line fits without wrapping."""
        return Text.from_markup(value).cell_len <= width

    def _ribbon_lines(self, width: int) -> list[str]:
        """Render the sleek, emoji-free Status ribbon across terminal widths."""
        from .state import context_style as _context_style

        state = self._state()
        busy = self._processing or state.processing
        suffix = "busy" if busy else "ready"

        val = resolve_style(f"ribbon.val.{suffix}")
        accent = resolve_style(f"ribbon.accent.{suffix}")
        status_style = resolve_style(f"ribbon.status.{suffix}")
        meta = resolve_style("ribbon.meta")
        ctx_style = resolve_style(
            _context_style(state.context_tokens, state.context_maximum)
        )
        pwr_raw = POWER_MANAGER.current_profile().mode
        pwr = {"performance": "perf", "balanced": "bal", "powersave": "save"}.get(
            pwr_raw, pwr_raw
        )

        model = escape(str(state.model or ""))
        provider = escape(str(state.provider or state.provider_mode or ""))
        provider_model = f"{provider}/{model}" if provider else model
        mode = escape(str(state.mode))
        caps_map = state.capabilities or {}
        if not state.thinking_enabled or caps_map.get("thinking") is False:
            thinking = "off"
            effort = "none"
        else:
            thinking = "on"
            api_effort = caps_map.get("thinking_effort") or caps_map.get(
                "reasoning_effort"
            )
            effort = escape(str(state.thinking_effort or api_effort or "medium"))
        permission = escape(str(state.permission_mode))
        tools_used = state.tools_used
        background = state.background_processes
        net_perm = "allow" if state.internet_allowed else "block"
        if not state.internet_online:
            net_perm = f"offline/{net_perm}"
        ctx_used = int(state.context_tokens or 0)
        ctx_max = int(state.context_maximum or 0)
        ctx_pct = int(state.percent())
        workspace = "on" if state.workspace_enabled else "off"
        rag = "on" if state.rag_enabled else "off"
        skills = state.skills_count

        accessible = bool(os.environ.get(ACCESSIBLE_ENV))
        if accessible:
            badge = "[BUSY]" if busy else "[READY]"
            caps = (
                ",".join(
                    f"{k}={v}"
                    for k, v in (state.capabilities or {}).items()
                    if str(v).lower() in {"yes", "true"}
                )
                or "none"
            )
        else:
            badge = "▸ BUSY" if busy else "● READY"
            caps = escape(capability_icons(state.capabilities))

        sep = f"[{meta}]│[/{meta}]"
        row_top_parts = [
            f"[{status_style}] {badge} [/{status_style}] [{accent}]{provider_model}[/{accent}]",
            f"[{val}]{mode}[/{val}]",
            f"{sep} think:[{val}]{thinking}({effort})[/{val}]",
            f"perm:[{val}]{permission}[/{val}]",
            f"net:[{val}]{net_perm}[/{val}]",
        ]
        row_bottom_parts = [
            f"ctx:[{ctx_style}]{ctx_pct}%[/{ctx_style}] ([{val}]{ctx_used:,}/{ctx_max:,}[/{val}])",
            f"pwr:[{val}]{pwr}[/{val}]",
            f"{sep} tools:[{val}]{tools_used}[/{val}]",
            f"bg:[{val}]{background}[/{val}]",
            f"ws:[{val}]{workspace}[/{val}]",
            f"rag:[{val}]{rag}[/{val}]",
            f"skills:[{val}]{skills}[/{val}]",
            f"{sep} caps:[{val}]{caps}[/{val}]",
        ]

        available = max(width - 4, 20)
        # 1. Wide terminal: fit all ribbon groups on a single line.
        single_parts = [
            *row_top_parts,
            f"{sep} {row_bottom_parts[0]}",
            *row_bottom_parts[1:],
        ]
        single_line = " · ".join(single_parts).replace(f" · {sep} ", f" {sep} ")
        if self._ribbon_fits(single_line, available):
            return [single_line]

        # 2. Very narrow terminal: show only the single primary status line.
        if width < 80:
            compact = self._pack_ribbon(row_top_parts, available, indent=2)[0]
            plain_len = Text.from_markup(compact).cell_len
            if plain_len <= available:
                return [compact]
            return [row_top_parts[0]]

        # 3. Medium terminal: fold cleanly into two (or wrapped) rows.
        rows: list[str] = []
        rows.extend(self._pack_ribbon(row_top_parts, available, indent=2))
        rows.extend(self._pack_ribbon(row_bottom_parts, available, indent=2))
        return rows

    def _pack_ribbon(
        self,
        parts: list[str],
        width: int,
        *,
        indent: int,
    ) -> list[str]:
        continuation = " " * indent
        lines: list[str] = []
        current = parts[0]
        for part in parts[1:]:
            candidate = f"{current} · {part}"
            if self._ribbon_fits(candidate, width):
                current = candidate
                continue
            tight = f"{current} ·{part}"
            if self._ribbon_fits(tight, width):
                current = tight
                continue
            lines.append(current)
            current = f"{continuation}{part}"
        lines.append(current)
        return lines

    def _ribbon_height(self, rows: list[str], width: int) -> int:
        available = max(width - 4, 20)
        content = sum(
            max(1, len(Text.from_markup(row).wrap(self.console, available)))
            for row in rows
        )
        return content + 2

    def _render_ribbon(self, rows: list[str] | None = None) -> Panel:
        if rows is None:
            from .console import console_size as _console_size

            rows = self._ribbon_lines(_console_size(self.console)[0])
        state = self._state()
        busy = self._processing or state.processing
        suffix = "busy" if busy else "ready"

        return Panel(
            Text.from_markup("\n".join(rows)),
            title=Text("Status", style=resolve_style("muted")),
            style=resolve_style(f"ribbon.bg.{suffix}"),
            border_style=resolve_style(f"border.ribbon.{suffix}"),
            padding=(0, 1),
        )

    def render(self) -> Layout:
        """Build the three-pane screen without entering it."""
        width, height = self._sync_console_size()
        ribbon_rows = self._ribbon_lines(width)
        ribbon_h = self._ribbon_height(ribbon_rows, width)
        input_h = self._input_height()
        chat_h = max(height - input_h - ribbon_h, 6)
        layout = Layout()
        layout.split_column(
            # The conversation takes whatever the fixed panes leave, so a
            # smaller render target crops the transcript instead of dropping
            # the ribbon below the screen.
            Layout(
                self._render_chat_pane(fill_height=False, pane_h=chat_h),
                name="chat",
                ratio=1,
            ),
            Layout(self._render_input_pane(), name="input", size=input_h),
            Layout(
                self._render_ribbon(ribbon_rows),
                name="ribbon",
                size=ribbon_h,
            ),
        )
        return layout

    def show(self) -> None:
        """Render the full screen once; retained for tests and fallbacks."""
        self._last_size = self._sync_console_size()
        self.console.print(self.render())

    def resize(self) -> None:
        """Repaint the layout at the terminal's current size."""
        size = self._sync_console_size()
        if size == self._last_size:
            return
        self._last_size = size
        if self._live is not None:
            # A shrink leaves the bottom rows of the taller frame behind the
            # shorter one; blank the screen first so no fragment survives.
            self.console.clear()
            self._paint_now()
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
            POWER_MANAGER.set_module_active("streaming", False)
        else:
            self.transcript.replace_streaming(item, content=content)
            POWER_MANAGER.set_module_active("streaming", True)
            POWER_MANAGER.mark_activity("stream")
        now = time.monotonic()
        if (
            force
            or now - self._last_stream_refresh
            >= POWER_MANAGER.stream_refresh_interval()
        ):
            self._last_stream_refresh = now
            self.refresh()

    def set_processing(self, active: bool) -> None:
        """Switch the input and ribbon between ready and busy states."""
        self._processing = bool(active)
        POWER_MANAGER.set_module_active("turn", self._processing)
        self.refresh()

    def refresh(self) -> None:
        with self._render_lock:
            if self._live is not None:
                self._live.update(self.render(), refresh=True)

    def _paint_now(self) -> None:
        """Paint the current frame synchronously instead of waiting for a tick.

        ``Live.update`` only stores the renderable; with an auto-refresh thread
        the frame reaches the terminal up to a tick later.  A reader that is
        about to take stdin has to know the frame it will type into is already
        on screen, so the ready marker is emitted only after this paint.
        """
        with self._render_lock:
            if self._live is not None:
                self._live.update(self.render(), refresh=True)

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
        if hasattr(signal, "SIGWINCH"):
            with contextlib.suppress(ValueError, OSError):
                self._prev_sigwinch = signal.getsignal(signal.SIGWINCH)
                signal.signal(signal.SIGWINCH, self._on_sigwinch)
        self._start_live()

    def _on_sigwinch(self, _signum: int, _frame: Any) -> None:
        self._resize_pending = True

    def _flush_pending_resize(self) -> None:
        if self._resize_pending:
            self._resize_pending = False
            self.resize()

    def _start_live(self) -> None:
        if self._live is not None or not self._started:
            return

        self._live = Live(
            self.render(),
            console=self.console,
            screen=True,
            auto_refresh=False,
        )
        self._live.start()

    @contextlib.contextmanager
    def console_prompt(self) -> Iterator[None]:
        """Suspend the live screen and transcript capture for a blocking console prompt."""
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

    def pause(self) -> None:
        """Alias for :meth:`pause_live` (steering input contract)."""
        self.pause_live()

    def resume(self) -> None:
        """Alias for :meth:`resume_live` (steering input contract)."""
        self.resume_live()

    def pause_live(self) -> None:
        """Leave the alternate screen while a blocking console prompt is shown."""
        if self._live is None:
            return
        with contextlib.suppress(Exception):  # noqa: BLE001 - best effort
            self._live.stop()
        from .terminal_shell import terminal_shell_active

        if terminal_shell_active():
            _write_tty_control("\x1b[?1049h\x1b[H")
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
        if self._live is not None:
            with contextlib.suppress(Exception):  # noqa: BLE001 - best effort
                self._live.stop()
            self._live = None
        self._started = False
        self._paused = False
        if hasattr(signal, "SIGWINCH") and self._prev_sigwinch is not None:
            with contextlib.suppress(ValueError, OSError):
                signal.signal(signal.SIGWINCH, self._prev_sigwinch)
            self._prev_sigwinch = None
        if _ACTIVE_SCREEN is self:
            _ACTIVE_SCREEN = None

    # ------------------------------------------------------------------
    # Input (Single-Screen Raw TTY Editor, Zero Alternate-Screen Flicker)
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # Completion
    # ------------------------------------------------------------------

    def _suggestions_for(self, text: str) -> tuple[Suggestion, ...]:
        completer = self._completer
        if completer is None or not text.strip():
            return ()
        try:
            suggestions = tuple(completer.suggestions(text))
        except Exception:  # noqa: BLE001 - completion must never break input
            return ()
        return suggestions[:5]

    def _refresh_suggestions(self) -> None:
        fresh = self._suggestions_for(self.input_buffer)
        if fresh != self._suggestions:
            self._suggestion_index = 0
        self._suggestions = fresh
        if self._suggestion_index >= len(fresh):
            self._suggestion_index = 0

    def _dismiss_suggestions(self) -> None:
        self._suggestions = ()
        self._suggestion_index = 0

    def _move_suggestion(self, delta: int) -> bool:
        if not self._suggestions:
            return False
        self._suggestion_index = (self._suggestion_index + delta) % len(
            self._suggestions
        )
        return True

    def _apply_suggestion(self, index: int) -> bool:
        """Apply one completion to the buffer; ``False`` when it changes nothing."""
        suggestion = self._suggestions[index]
        if getattr(suggestion, "disabled", False):
            return False
        new_buffer = (
            self.input_buffer[: suggestion.start]
            + suggestion.replacement
            + self.input_buffer[suggestion.end :]
        )
        if new_buffer == self.input_buffer:
            return False
        self.input_buffer = new_buffer
        self._suggestion_index = index
        self._dismiss_suggestions()
        self._refresh_suggestions()
        self.refresh()
        return True

    def _accept_suggestion(self) -> bool:
        """Apply the selected completion to the buffer.

        Every Tab press resolves to a deterministic outcome: an auto-fill of
        the command/token (or its first argument for toggle-type commands) or
        a state toggle.  Repeated Tab cycles through the available suggestions
        instead of re-echoing the current line, so a press is never a no-op.
        """
        if not self._suggestions:
            return False
        count = len(self._suggestions)
        for offset in range(count):
            index = (self._suggestion_index + offset) % count
            if self._apply_suggestion(index):
                return True
        # Every suggestion re-echoes the current line: keep the text and dismiss.
        self._dismiss_suggestions()
        self.refresh()
        return True

    def _accept_selected_suggestion(self) -> bool:
        """Fill the highlighted completion, so Enter selects instead of running."""
        if not self._suggestions:
            return False
        return self._apply_suggestion(self._suggestion_index)

    @property
    def suggestions(self) -> tuple[Suggestion, ...]:
        """The completions currently offered for the input line."""
        return self._suggestions

    def _history_entries(self) -> list[str]:
        history = self._input_history
        if history is None:
            return []
        if hasattr(history, "get_strings"):
            raw = list(history.get_strings())
        elif isinstance(history, (list, tuple)):
            raw = list(history)
        else:
            return []
        return [str(item) for item in raw if str(item).strip()]

    def _step_history(self, delta: int) -> None:
        entries = self._history_entries()
        if not entries:
            return
        if delta < 0:
            if self._history_pos is None:
                self._history_draft = self.input_buffer
                self._history_pos = len(entries) - 1
            else:
                self._history_pos = max(0, self._history_pos - 1)
            self.input_buffer = entries[self._history_pos]
        else:
            if self._history_pos is None:
                return
            nxt = self._history_pos + 1
            if nxt >= len(entries):
                self._history_pos = None
                self.input_buffer = self._history_draft
            else:
                self._history_pos = nxt
                self.input_buffer = entries[nxt]
        self._dismiss_suggestions()
        self.refresh()

    def _clear_input(self) -> None:
        self.input_buffer = ""
        self._history_pos = None
        self._history_draft = ""
        self._dismiss_suggestions()
        self.refresh()

    def _submit_buffer(self) -> str:
        result = self.input_buffer.strip()
        if (
            result
            and self._input_history is not None
            and hasattr(self._input_history, "append_string")
        ):
            with contextlib.suppress(Exception):  # noqa: BLE001 - best effort history append
                self._input_history.append_string(result)
        self.input_buffer = ""
        self._history_pos = None
        self._history_draft = ""
        self._dismiss_suggestions()
        self.scroll_offset = 0
        self.line_scroll_offset = 0
        self._scroll_pinned_top = False
        self.refresh()
        return result

    def _consume_stream(
        self,
        fd: int,
        *,
        live: bool,
        should_stop: Callable[[], bool] | None = None,
        is_paused: Callable[[], bool] | None = None,
    ) -> str | None:
        """Consume keystrokes until Enter, EOF, an interrupt, a pause or stop.

        One loop serves both the between-turn prompt and the live steering
        reader; ``live`` only changes how Ctrl+C, an empty Enter and a pause
        are interpreted.  ``select`` keeps both paths responsive to a stop or a
        permission prompt that needs stdin back.
        """
        half_page = max(4, self._pane_height() // 2)
        scroll_map = {
            "[5~": half_page,
            "[6~": -half_page,
            "[1;2A": 1,
            "[1;2B": -1,
        }
        # Paint before announcing: a PTY driver that reacts to the marker must
        # never snapshot or type into a frame that is still being drawn.
        self._paint_now()
        _announce_input_ready(live=live)
        while True:
            if should_stop is not None and should_stop():
                return None
            if is_paused is not None and is_paused():
                return None
            self._flush_pending_resize()
            poll_timeout = POWER_MANAGER.select_timeout(
                live=bool(live or should_stop is not None or is_paused is not None)
            )
            ready, _, _ = select.select([fd], [], [], poll_timeout)
            if not ready:
                continue
            POWER_MANAGER.mark_activity("keystroke")
            ch = os.read(fd, 1).decode("utf-8", errors="ignore")
            if not ch:
                if live:
                    return None
                raise EOFError
            if ch == "\x1b":
                seq = _read_ansi_escape(fd)
                if not seq:
                    # A lone Escape closes the completion list.
                    self._dismiss_suggestions()
                    self.refresh()
                    continue
                if seq == "[200~":
                    pasted = _read_bracketed_paste(fd)
                    if pasted:
                        self.input_buffer += pasted
                        self._refresh_suggestions()
                        self.refresh()
                    continue
                ext_key = _classify_extended_key(seq)
                if ext_key is not None:
                    if ext_key == "IGNORE":
                        continue
                    if ext_key == "ESC":
                        self._dismiss_suggestions()
                        self.refresh()
                        continue
                    ch = ext_key
                elif seq.startswith(("[", "O")):
                    if seq in {"[A", "[B"}:
                        if self._suggestions:
                            # Up walks toward the first completion and Down toward
                            # the last, matching the list's top-to-bottom order.
                            self._move_suggestion(-1 if seq == "[A" else 1)
                            self.refresh()
                        else:
                            self._step_history(-1 if seq == "[A" else 1)
                    elif seq in {"[H", "[1~", "OH"}:
                        self.scroll_to_top()
                    elif seq in {"[F", "[4~", "OF"}:
                        self.scroll_to_bottom()
                    elif seq in scroll_map:
                        self.scroll_lines(scroll_map[seq])
                    continue
                else:
                    # Escape followed by an ordinary key: dismiss completions and
                    # handle that key normally instead of dropping it.
                    self._dismiss_suggestions()
                    ch = seq
            if ch in ("\r", "\n"):
                if live and not self.input_buffer.strip():
                    continue
                # Enter fills the highlighted completion first, unless the user
                # already Tab-cycled to a complete /thinking or /effort value.
                stripped = self.input_buffer.strip()
                parts = stripped.split()
                already_complete_toggle = len(parts) == 2 and (
                    (parts[0] == "/thinking" and parts[1] in {"on", "off"})
                    or (parts[0] == "/effort" and parts[1] in {"low", "medium", "high"})
                )
                if (
                    not already_complete_toggle
                    and self._suggestions
                    and self._accept_selected_suggestion()
                ):
                    continue
                return self._submit_buffer()
            if ch == "\x03":
                if self.input_buffer:
                    self._clear_input()
                    continue
                if live:
                    # Raw mode owns the interrupt byte, so during a run it
                    # means "stop this turn" instead of killing the process.
                    self._clear_input()
                    return "/stop"
                raise KeyboardInterrupt
            if ch == "\x04":
                if not self.input_buffer:
                    if live:
                        return None
                    raise EOFError
                continue
            if ch in ("\x7f", "\b"):
                if self.input_buffer:
                    self.input_buffer = self.input_buffer[:-1]
                    self._refresh_suggestions()
                    self.refresh()
                continue
            if ch == "\x15":
                self._clear_input()
                continue
            if ch == "\t":
                self._accept_suggestion()
                continue
            if ch.isprintable():
                self.input_buffer += ch
                self._refresh_suggestions()
                self.refresh()

    def _read_line_raw_tty(self) -> str:
        """Read input live inside the bottom input box while handling scroll & Ctrl+C."""
        with _raw_terminal_input() as fd:
            if fd is None:
                line = sys.stdin.readline()
                if not line:
                    raise EOFError
                return line.strip()
            return self._consume_stream(fd, live=False) or ""

    async def read_line(self) -> str:
        """Read one line inside the persistent Live screen without leaving it."""
        if not self._started:
            self.start()
        self.input_buffer = ""
        self.prompt_active = True
        self.scroll_offset = 0
        self.line_scroll_offset = 0
        self._scroll_pinned_top = False
        self.set_processing(False)
        self.refresh()
        try:
            if _is_real_tty():
                with contextlib.suppress(Exception):  # noqa: BLE001 - marker is best effort
                    (sys.__stdout__ or sys.stdout).write(self._prompt_marker)
                    (sys.__stdout__ or sys.stdout).flush()
            if self._prompt_reader is not None:
                return (await self._prompt_reader()).strip()
            if not _is_real_tty():
                return self.console.input("User: ", markup=False).strip()
            return await asyncio.to_thread(self._read_line_raw_tty)
        finally:
            self.prompt_active = False
            self.input_buffer = ""
            self.scroll_offset = 0
            self.line_scroll_offset = 0
            self._scroll_pinned_top = False
            self.refresh()

    # ------------------------------------------------------------------
    # Live input during a turn
    # ------------------------------------------------------------------

    @property
    def live_input_active(self) -> bool:
        """Whether the pane is currently reading steering input."""
        return self._live_input

    def begin_live_input(self, hint: str = "") -> None:
        """Turn the pane into a steering prompt while a turn is running."""
        self._live_input = True
        self._live_hint = hint or (
            "Enter steers the turn · /stop cancels · Tab completes"
        )
        self.input_buffer = ""
        self._dismiss_suggestions()
        self.refresh()

    def end_live_input(self) -> None:
        """Return the pane to its between-turn prompt."""
        if not self._live_input:
            return
        self._live_input = False
        self._live_hint = ""
        self.input_buffer = ""
        self._dismiss_suggestions()
        self.refresh()

    def read_live_line(
        self,
        *,
        should_stop: Callable[[], bool] | None = None,
        is_paused: Callable[[], bool] | None = None,
    ) -> str | None:
        """Read one steering line in the pane while a turn runs.

        Runs on the steering thread and returns ``None`` as soon as the reader
        is asked to pause or stop, leaving raw mode before it does so the
        permission prompt can take stdin back.
        """
        if not self._started:
            self.start()
        while True:
            if should_stop is not None and should_stop():
                return None
            if is_paused is not None and is_paused():
                time.sleep(POWER_MANAGER.pause_poll_interval())
                continue
            with _raw_terminal_input() as fd:
                if fd is None:
                    return None
                result = self._consume_stream(
                    fd, live=True, should_stop=should_stop, is_paused=is_paused
                )
            if result is not None:
                return result
            if should_stop is None or is_paused is None:
                return None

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
    completer: Any = None,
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
        completer=completer,
    )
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
