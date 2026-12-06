"""SessionUI facade: the single object the runtime talks to for chrome.

Business modules never call ``console.print`` for status, labels or turn
summaries; they go through this facade so the terminal stays coherent.
"""

from __future__ import annotations

import contextlib
import os
import time
from typing import Any

from .console import console as _shared_console
from .ribbon import status_ribbon
from .state import StatusState
from .status_bar import StatusBar
from .theme import ACCESSIBLE_ENV
from .turn import TurnReport

# Every live facade registers itself so an abort or an unexpected exception can
# still close the session surface from the runtime's single shutdown path.
_ACTIVE_SESSIONS: set[SessionUI] = set()


def close_active_sessions() -> None:
    """Close every session that is still open (idempotent safety net).

    Exit points call ``SessionUI.close`` themselves; this is the one net that
    catches an abort or an exception unwinding past them, so a session can
    never leave a live footer or chat surface behind.
    """
    for session in tuple(_ACTIVE_SESSIONS):
        session.close()


class SessionUI:
    def __init__(
        self,
        console: Any = None,
        *,
        status_bar: bool = True,
    ) -> None:
        self.console = console if console is not None else _shared_console
        self.status_bar_enabled = bool(status_bar)
        self._model: Any = None
        self._permission: str = "auto"
        self._output_tokens: Any = None
        self._provider: str = ""
        self._provider_mode: str = ""
        self._mode: str = "chat"
        self._thinking_enabled: bool = False
        self._thinking_effort: str = "med"
        self._skills_count: int = 0
        self._capabilities: dict[str, Any] = {}
        self._rag_enabled: bool = True
        self._tools_used: int = 0
        self._internet_online: bool = True
        self._internet_allowed: bool = True
        self._workspace_enabled: bool = True
        self._context_used: int = 0
        self._context_max: int = 0
        self._bg: int = 0
        self._processing: bool = False
        self._footer = StatusBar(
            self.console, self._current_state, enabled=self.status_bar_enabled
        )
        self._turn_start: float | None = None
        self._generation: Any = None
        self._screen: Any = None
        self._closed: bool = False
        _ACTIVE_SESSIONS.add(self)

    def _current_state(self) -> StatusState:
        return StatusState(
            model=self._model,
            context_tokens=self._context_used,
            context_maximum=self._context_max,
            permission_mode=self._permission,
            output_tokens=self._output_tokens,
            background_processes=self._bg,
            provider=self._provider,
            provider_mode=self._provider_mode,
            mode=self._mode,
            thinking_enabled=self._thinking_enabled,
            thinking_effort=self._thinking_effort,
            skills_count=self._skills_count,
            capabilities=dict(self._capabilities),
            rag_enabled=self._rag_enabled,
            tools_used=self._tools_used,
            internet_online=self._internet_online,
            internet_allowed=self._internet_allowed,
            workspace_enabled=self._workspace_enabled,
            processing=self._processing,
        )

    def bind(
        self,
        *,
        model: Any = None,
        permission: str | None = None,
        output_tokens: Any = None,
        provider: str | None = None,
        provider_mode: str | None = None,
        mode: str | None = None,
        thinking_enabled: bool | None = None,
        thinking_effort: str | None = None,
        skills_count: int | None = None,
        capabilities: dict[str, Any] | None = None,
        rag_enabled: bool | None = None,
        tools_used: int | None = None,
        internet_online: bool | None = None,
        internet_allowed: bool | None = None,
        workspace_enabled: bool | None = None,
        **kwargs: Any,
    ) -> None:
        if model is not None:
            self._model = model
        if permission is not None:
            self._permission = permission
        if output_tokens is not None:
            self._output_tokens = output_tokens
        if provider is not None:
            self._provider = str(provider)
        if provider_mode is not None:
            self._provider_mode = str(provider_mode)
        if mode is not None:
            self._mode = str(mode)
        if thinking_enabled is not None:
            self._thinking_enabled = bool(thinking_enabled)
        if thinking_effort is not None:
            self._thinking_effort = str(thinking_effort)
        if skills_count is not None:
            self._skills_count = int(skills_count)
        if capabilities is not None:
            self._capabilities = dict(capabilities)
        if rag_enabled is not None:
            self._rag_enabled = bool(rag_enabled)
        if tools_used is not None:
            self._tools_used = int(tools_used)
        if internet_online is not None:
            self._internet_online = bool(internet_online)
        if internet_allowed is not None:
            self._internet_allowed = bool(internet_allowed)
        if workspace_enabled is not None:
            self._workspace_enabled = bool(workspace_enabled)
        # Accept common alias names so callers can bind facts either by their
        # StatusState field names or by shorter runtime-friendly names.
        alias_map = {
            "agent_mode": "mode",
            "execution_mode": "mode",
            "tools": "tools_used",
            "tool_count": "tools_used",
            "tools_count": "tools_used",
            "network_online": "internet_online",
            "online": "internet_online",
            "network_allowed": "internet_allowed",
            "internet_consent": "internet_allowed",
            "network_consent": "internet_allowed",
            "workspace": "workspace_enabled",
            "rag": "rag_enabled",
            "rag_active": "rag_enabled",
            "skills": "skills_count",
            "caps": "capabilities",
            "thinking": "thinking_enabled",
        }
        for key, value in kwargs.items():
            target = alias_map.get(key, key)
            if target == "mode" and value is not None:
                self._mode = str(value)
            elif target == "tools_used" and value is not None:
                self._tools_used = int(value)
            elif target == "internet_online" and value is not None:
                self._internet_online = bool(value)
            elif target == "internet_allowed" and value is not None:
                self._internet_allowed = bool(value)
            elif target == "workspace_enabled" and value is not None:
                self._workspace_enabled = bool(value)
            elif target == "rag_enabled" and value is not None:
                self._rag_enabled = bool(value)
            elif target == "skills_count" and value is not None:
                self._skills_count = int(value)
            elif target == "capabilities" and value is not None:
                self._capabilities = dict(value)
            elif target == "thinking_enabled" and value is not None:
                self._thinking_enabled = bool(value)
            elif target == "thinking_effort" and value is not None:
                self._thinking_effort = str(value)
            elif target == "provider" and value is not None:
                self._provider = str(value)
            elif target == "provider_mode" and value is not None:
                self._provider_mode = str(value)
        self._footer.update(self._current_state())
        self._refresh_screen()
        # The footer owns the ribbon: Mode A paints it live and Mode B prints
        # it as each turn's closing line, so no copy is printed here.
        self._footer.start()

    def set_processing(self, active: bool) -> None:
        """Publish the turn's busy state to the footer and chat surface."""
        self._processing = bool(active)
        if self._processing:
            self._footer.set_busy("working", "processing")
        else:
            self._footer.clear_busy()
        self._footer.update(self._current_state())
        self._sync_chat_screen()

    def _refresh_screen(self) -> None:
        screen = self._screen
        if screen is None:
            from .chat_screen import active_chat_screen

            screen = active_chat_screen()
        if screen is not None and hasattr(screen, "refresh"):
            screen.refresh()

    def _sync_chat_screen(self) -> None:
        from .chat_screen import active_chat_screen

        screen = self._screen or active_chat_screen()
        if screen is not None:
            screen.set_processing(self._processing)

    def suspend_status_bar(self) -> None:
        """Hand the ribbon to the full-screen chat surface."""
        self._footer.set_enabled(False)

    def resume_status_bar(self) -> None:
        """Return ribbon ownership to the footer after the screen exits."""
        self._footer.set_enabled(bool(self.status_bar_enabled))

    def set_context(self, used: Any, maximum: Any) -> None:
        try:
            self._context_used = int(used)
        except TypeError, ValueError:
            self._context_used = 0
        try:
            self._context_max = int(maximum)
        except TypeError, ValueError:
            self._context_max = 0
        self._footer.update(self._current_state())
        self._refresh_screen()

    def ribbon_text(
        self, *, width: int | None = None, accessible: bool | None = None
    ) -> str:
        """Return the full status ribbon for use as a prompt toolbar.

        Width-aware segment dropping keeps it usable on narrow terminals.
        ``accessible`` defaults to the ``PRIVATE_AGENT_ACCESSIBLE`` setting.
        """
        if accessible is None:
            accessible = bool(os.environ.get(ACCESSIBLE_ENV))
        if width is None:
            try:
                width = int(getattr(self.console, "width", 0) or 0)
            except TypeError, ValueError:
                width = 0
        if not width:
            try:
                import shutil

                width = shutil.get_terminal_size().columns
            except OSError, ValueError:
                width = 80
        return status_ribbon(self._current_state(), width=width, accessible=accessible)

    def turn_started(self, user_input: str = "") -> TurnReport:
        self._turn_start = time.monotonic()
        self._generation = None
        self._processing = True
        report = TurnReport(start_time=self._turn_start, model=self._model)
        self._footer.start()
        self._sync_chat_screen()
        return report

    def set_generation(self, stats: Any) -> None:
        self._generation = stats
        if stats is not None:
            with contextlib.suppress(Exception):
                self._output_tokens = getattr(
                    stats, "output_tokens", self._output_tokens
                )

    def turn_finished(self, report: TurnReport | None = None) -> None:
        self._processing = False
        self._sync_chat_screen()
        if report is not None and getattr(report, "start_time", None) is not None:
            start = report.start_time
        elif self._turn_start is not None:
            start = self._turn_start
        else:
            start = time.monotonic()
        if report is None:
            report = TurnReport(
                start_time=start, model=self._model, generation=self._generation
            )
        else:
            if getattr(report, "generation", None) is None:
                report.generation = self._generation
        self.console.print(f"[dim success]{report.summary_line()}[/dim success]")
        self._footer.turn_finished()

    def print_markup(self, text: Any) -> None:
        """Print a pre-formatted (markup) chrome line through the shared console."""
        self.console.print(text)

    def print(self, *args: Any, **kwargs: Any) -> None:
        """Passthrough to the shared console so all output has one owner."""
        self.console.print(*args, **kwargs)

    def set_mode(self, mode: Any) -> None:
        self._mode = str(mode)
        self._footer.update(self._current_state())
        self._refresh_screen()

    def set_tools_used(self, count: Any) -> None:
        self._tools_used = int(count)
        self._footer.update(self._current_state())
        self._refresh_screen()

    def record_tool_call(self) -> None:
        self._tools_used += 1
        self._footer.update(self._current_state())
        self._refresh_screen()

    def increment_tools_used(self) -> None:
        self.record_tool_call()

    def set_internet(
        self, *, online: bool | None = None, allowed: bool | None = None
    ) -> None:
        if online is not None:
            self._internet_online = bool(online)
        if allowed is not None:
            self._internet_allowed = bool(allowed)
        self._footer.update(self._current_state())
        self._refresh_screen()

    def set_network(self, **kwargs: Any) -> None:
        self.set_internet(**kwargs)

    def set_workspace_enabled(self, enabled: bool) -> None:
        self._workspace_enabled = bool(enabled)
        self._footer.update(self._current_state())
        self._refresh_screen()

    def set_workspace(self, enabled: bool) -> None:
        self.set_workspace_enabled(enabled)

    def attach_screen(self, screen: Any) -> None:
        """Make the chat surface part of this session's single teardown path."""
        if self._closed:
            if screen is not None:
                screen.stop()
            return
        self._screen = screen

    @property
    def closed(self) -> bool:
        return self._closed

    def close(self) -> None:
        """Close the session exactly once: footer first, then its chat surface.

        Every application exit point (the ``exit`` command, EOF, Ctrl+C and the
        error paths) calls this, and ``close_active_sessions`` repeats it as a
        safety net.  The guard keeps a second call a no-op instead of a
        double teardown.
        """
        if self._closed:
            return
        self._closed = True
        _ACTIVE_SESSIONS.discard(self)
        self._footer.stop()
        screen = self._screen
        self._screen = None
        if screen is not None:
            screen.stop()


def start_session_surface(
    *,
    console: Any,
    status_bar: bool,
    model: Any,
    permission: str,
    provider: str,
    thinking_enabled: bool,
    thinking_effort: str,
    skills_count: int,
    capabilities: dict[str, Any],
    rag_enabled: bool,
    internet_online: bool,
    internet_allowed: bool,
    workspace_root: Any,
    skills: Any,
    input_history: Any,
    non_interactive: bool,
    show_welcome: bool,
    banner: Any = None,
    completer: Any = None,
    mode: str | None = None,
) -> tuple[SessionUI, Any]:
    """Bind the session facade and start the persistent chat surface when possible."""
    session_ui = SessionUI(console=console, status_bar=status_bar)
    session_ui.bind(
        model=model,
        permission=permission,
        provider=provider,
        thinking_enabled=thinking_enabled,
        thinking_effort=thinking_effort,
        skills_count=skills_count,
        capabilities=capabilities,
        rag_enabled=rag_enabled,
        mode=mode or ("rag" if rag_enabled else "chat"),
        workspace_enabled=True,
        internet_online=internet_online,
        internet_allowed=internet_allowed,
        tools_used=0,
    )
    screen = None
    if not non_interactive:
        from .chat_screen import start_session_screen

        screen = start_session_screen(
            session_ui,
            console=console,
            workspace_root=workspace_root,
            skills=skills,
            input_history=input_history,
            banner=banner,
            completer=completer,
        )
    session_ui.attach_screen(screen)
    if show_welcome and not non_interactive and screen is None:
        from .startup import welcome_panel

        session_ui.print(welcome_panel(model, workspace_root))
    return session_ui, screen


__all__ = [
    "SessionUI",
    "close_active_sessions",
    "notify_tool_call",
    "start_session_surface",
]


def notify_tool_call() -> None:
    """Increment the live tool counter on every active SessionUI."""
    for ui in list(_ACTIVE_SESSIONS):
        ui.record_tool_call()
