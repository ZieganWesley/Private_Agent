"""Reusable PTY runner and ANSI screen rendering for CLI integration tests."""

from __future__ import annotations

import contextlib
import os
import re
import subprocess
import sys
import time
from collections import deque
from collections.abc import Callable, Sequence
from pathlib import Path

if sys.platform != "win32":
    import fcntl
    import pty
    import select
    import struct
    import termios
else:  # pragma: no cover - PTY tests are skipped on Windows
    fcntl = pty = select = struct = termios = None

HARNESS = r"""
import asyncio
import fcntl
import os
import sys
from pathlib import Path
import termios

# Make the PTY the controlling terminal so TIOCSWINSZ delivers SIGWINCH to
# prompt_toolkit, exactly like a real terminal resize.
if sys.platform != "win32":
    try:
        fcntl.ioctl(0, termios.TIOCSCTTY, 0)
    except OSError:
        pass

sys.path.insert(0, os.environ["PA_SRC"])

import agent.runtime as runtime
from agent.session.session_types import ProviderSelection, SessionSetup
from types import SimpleNamespace
from database import PersistentMemory
from langchain_core.messages import AIMessage
from sandbox import SandboxManager


class _FakeLLM:
    def __init__(self):
        self.calls = 0
        self.requests = 0

    def bind_tools(self, tools):
        return self

    async def ainvoke(self, messages):
        self.requests += 1
        prompt_log = os.environ.get("PA_PTY_PROMPTS")
        if prompt_log:
            humans = [m for m in messages if getattr(m, "type", "") == "human"]
            text = str(humans[-1].content) if humans else ""
            with open(prompt_log, "a", encoding="utf-8") as handle:
                handle.write(text + "\n<<<REQUEST>>>\n")
        slow_turns = int(os.environ.get("PA_PTY_SLOW_TURNS") or 0)
        if self.requests <= slow_turns:
            await asyncio.sleep(float(os.environ.get("PA_PTY_SLOW_TURN") or 1.0))
            # Written only after the whole slow call finishes, so a cancelled
            # turn leaves no record. This proves cancellation without timing.
            slow_done = os.environ.get("PA_PTY_SLOW_DONE")
            if slow_done:
                with open(slow_done, "a", encoding="utf-8") as handle:
                    handle.write(f"{self.requests}\n")
            return AIMessage(content=f"slow turn {self.requests} complete")
        if os.environ.get("PA_PTY_LIVE"):
            return AIMessage(content=f"turn {self.requests} evidence")
        if os.environ.get("PA_PTY_TRANSCRIPT_OUTPUT"):
            self.calls += 1
            if self.calls == 1:
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "pty_probe",
                            "args": {"query": "resize reflow"},
                            "id": "pty-transcript-call",
                        }
                    ],
                )
            return AIMessage(
                content=(
                    "Final answer survives the resize reflow with its full text."
                )
            )
        if os.environ.get("PA_PTY_SHELL_TOOL_CALL"):
            self.calls += 1
            if self.calls == 1:
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "run_shell_command",
                            "args": {"command": "echo PTY_SHELL_OK"},
                            "id": "pty-shell-call",
                        }
                    ],
                )
            return AIMessage(content="shell command completed")
        if not os.environ.get("PA_PTY_TOOL_CALL"):
            raise RuntimeError("the PTY test must not call the model")
        self.calls += 1
        if self.calls == 1:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "web_search",
                        "args": {"query": "release notes for the local runtime"},
                        "id": "pty-network-call",
                    }
                ],
            )
        return AIMessage(content="network request declined")


async def _prepare_session(**_kwargs):
    workspace = os.environ["PA_WORKSPACE"]
    SandboxManager.set_root(workspace)
    return SessionSetup(
        memory=PersistentMemory(db_path=os.environ["PA_DB"]),
        local_runtimes=[],
        isolation_warning=None,
        vectorstore=None,
        docs_input="",
        is_rag_active=False,
        rag_signature=None,
        rag_last_check=0.0,
        skills_folder_input="",
        loaded_skills={},
        mode_label="pty-test",
        session_id="pty-session",
        network_consent_state={},
        thinking_enabled=False,
        thinking_effort="medium",
        permission_mode="full",
    )


async def _choose_provider(**_kwargs):
    from ui.startup import ready_header

    runtime.console.print(
        ready_header(
            model="pty-model",
            provider="Local (pty-local)",
            permission="Full",
            isolation="Available — bubblewrap + prlimit",
            workspace=os.environ["PA_WORKSPACE"],
            rag="disabled",
            rag_active=False,
            skills=0,
            capabilities={},
            width=(
                runtime.console.size[0]
                if isinstance(runtime.console.size, tuple)
                else getattr(runtime.console.size, "width", 80)
            ),
        )
    )
    model = _FakeLLM()
    return ProviderSelection(
        provider_type="local",
        selected_model="pty-model",
        capabilities={
            "tools": False,
            "function_calls": False,
            "structured_output": False,
            "thinking": False,
            "vision": False,
            "audio": False,
            "context_window": 4096,
        },
        llm=model,
        llm_with_tools=model,
        tools_list=[],
        selected_local_runtime=SimpleNamespace(
            name="pty-local", models=["pty-model"], base_url="http://127.0.0.1:1"
        ),
        include_private_context=False,
        startup_memory_context="",
        chat_history=[],
        context_summary="",
        session_summary_saved=True,
        available_models=[],
    )


async def _prompt_user_input(*_args, **_kwargs):
    # The sentinel is an OSC sequence, so it marks the live prompt without
    # showing up on screen; action markers elsewhere can never match it.
    sys.stdout.write("\x1b]1337;pa-prompt\x07User: ")
    sys.stdout.flush()
    line = sys.stdin.readline()
    return "exit" if not line else line.strip()


if os.environ.get("PA_REAL_PROMPT"):
    from agent.interactive import prompt_user_input as _real_prompt_user_input

    async def _prompt_user_input(*args, **kwargs):
        sys.stdout.write("\x1b]1337;pa-prompt\x07")
        sys.stdout.flush()
        return await _real_prompt_user_input(*args, **kwargs)


if os.environ.get("PA_PTY_REAL_SETUP"):
    import ui.menu as ui_menu

    def _menu_default(_title, options, *, default=None, **_kwargs):
        values = [value for value, _label in options]
        return default if default in values else values[0]

    ui_menu.select_menu = _menu_default
    runtime._discover_available_local_runtimes = lambda: [
        SimpleNamespace(
            name="pty-local",
            models=["pty-model"],
            base_url="http://127.0.0.1:1",
            kind="openai",
        )
    ]
    # provider_selection imports this from agent.model_selection, so the
    # fake must replace it at the source; patching only the runtime proxy
    # module would leave the real client (and a real connection) in use.
    import agent.model_selection as _model_selection

    def _fake_chat_model(*_args, **_kwargs):
        return _FakeLLM()

    _model_selection._make_selected_local_chat_model = _fake_chat_model
    # Modules that imported the builder by name bind it at import time, so
    # the fake must also replace the name in each importer's namespace.
    import agent.provider_selection as _provider_selection
    import agent.providers.provider_fallback as _provider_fallback

    _provider_selection._make_selected_local_chat_model = _fake_chat_model
    _provider_fallback._make_selected_local_chat_model = _fake_chat_model
    runtime._make_selected_local_chat_model = _fake_chat_model
    # RAG route resolution needs a live endpoint; the PTY has none, so skip
    # the interactive on-device prompts and let indexing (if any) start after
    # confirmation instead.
    import rag.rag_routes as _rag_routes
    import rag.rag_startup as _rag_startup

    _rag_routes.resolve_rag_routes = lambda **_kwargs: (None, None)
    _rag_startup.resolve_rag_routes = lambda **_kwargs: (None, None)
    runtime.inspect_openai_compatible_model_capabilities = lambda *_args, **_kwargs: {
        "tools": False,
        "function_calls": False,
        "structured_output": False,
        "thinking": False,
        "vision": False,
        "audio": False,
        "context_window": 4096,
    }
elif os.environ.get("PA_PTY_REAL_MENUS"):
    import ui.config_flow as config_flow
    import ui.directory_picker as directory_picker
    from database import PersistentMemory

    _seeded = PersistentMemory()
    _seeded.save_message("pty-session", "human", "hello")
    _seeded.close()

    directory_picker.pick_directory = lambda *args, **kwargs: Path(
        os.environ["PA_WORKSPACE"]
    )
    config_flow.resolve_rag_path = lambda *args, **kwargs: ""

    runtime._discover_available_local_runtimes = lambda: [
        SimpleNamespace(
            name="pty-alpha",
            models=["alpha-1", "alpha-2"],
            base_url="http://127.0.0.1:1",
            kind="openai",
        ),
        SimpleNamespace(
            name="pty-beta",
            models=["beta-1"],
            base_url="http://127.0.0.1:2",
            kind="openai",
        ),
    ]
    runtime._make_selected_local_chat_model = lambda *_args, **_kwargs: _FakeLLM()
    runtime.inspect_openai_compatible_model_capabilities = lambda *_args, **_kwargs: {
        "tools": False,
        "function_calls": False,
        "structured_output": False,
        "thinking": False,
        "vision": False,
        "audio": False,
        "context_window": 4096,
    }
else:
    runtime._prepare_session = _prepare_session
    runtime._choose_provider = _choose_provider
runtime.prompt_user_input = _prompt_user_input
runtime.SHOW_WELCOME_SCREEN = False
runtime.SHOW_TURN_DIVIDER = False
runtime.STATUS_BAR = True

if os.environ.get("PA_TOOL_MARKER"):
    from tools import AVAILABLE_TOOLS

    class _MarkerTool:
        async def ainvoke(self, args):
            with open(os.environ["PA_TOOL_MARKER"], "w", encoding="utf-8") as handle:
                handle.write(str(args))
            return "searched"

    AVAILABLE_TOOLS["web_search"] = _MarkerTool()
    runtime.ENABLE_WEB_RESEARCH = True
    runtime.WEB_RESEARCH_CONSENT = "ask"
    runtime.has_internet_connection = lambda: True

if os.environ.get("PA_PTY_TRANSCRIPT_OUTPUT"):
    from tools import AVAILABLE_TOOLS
    from ui.console import console
    from ui.markup import citation_line

    class _TranscriptProbe:
        async def ainvoke(self, _args):
            console.print("[bold info][Retrieved Sources][/bold info]")
            console.print(
                citation_line(
                    "PTY Citation: resize reflow source https://example.test/source"
                )
            )
            console.print(
                "[warning][PTY Warning][/warning] warning output survives resize reflow"
            )
            return "tool output: probe completed and must survive resize reflow"

    AVAILABLE_TOOLS["pty_probe"] = _TranscriptProbe()

from cli import main

sys.argv = ["private-agent"]
main()
"""

_OSC = re.compile(r"\x1b\].*?(?:\x07|\x1b\\)", re.DOTALL)
_CSI = re.compile(r"\x1b\[([0-9;?]*)([@-~])")


def plain_text(raw: str) -> str:
    """Strip ANSI styling while keeping the literal text the terminal showed."""
    return _CSI.sub("", _OSC.sub("", raw))


def ansi_screen(raw: str) -> str:
    """Render the subset of ANSI a Rich Live footer emits into plain lines."""
    lines: list[list[str]] = [[]]
    row = column = 0

    def ensure() -> None:
        while len(lines) <= row:
            lines.append([])
        while len(lines[row]) <= column:
            lines[row].append(" ")

    index = 0
    while index < len(raw):
        char = raw[index]
        if char == "\x1b":
            osc = _OSC.match(raw, index)
            if osc is not None:
                index = osc.end()
                continue
            csi = _CSI.match(raw, index)
            if csi is not None:
                params, final = csi.group(1), csi.group(2)
                numbers = [
                    int(part) if part.isdigit() else 0
                    for part in params.lstrip("?").split(";")
                    if part
                ]
                amount = numbers[0] if numbers else 0
                if final == "A":
                    row = max(0, row - (amount or 1))
                elif final == "B":
                    row += amount or 1
                elif final == "C":
                    column += amount or 1
                elif final == "D":
                    column = max(0, column - (amount or 1))
                elif final == "G":
                    column = max(0, (amount or 1) - 1)
                elif final == "d":
                    row = max(0, (amount or 1) - 1)
                elif final in {"H", "f"}:
                    row = max(0, (numbers[0] if numbers else 1) - 1)
                    column = max(0, (numbers[1] if len(numbers) > 1 else 1) - 1)
                elif final == "K":
                    ensure()
                    if amount == 0:
                        del lines[row][column:]
                    elif amount == 1:
                        lines[row][: column + 1] = [" "] * (column + 1)
                    else:
                        lines[row] = []
                elif final == "h" and any(value in params for value in ("1049", "47")):
                    # Entering the alternate screen gives a fresh canvas.
                    lines = [[]]
                    row = column = 0
                elif final == "J":
                    ensure()
                    if amount == 2:
                        lines = [[] for _ in lines]
                        row = column = 0
                    elif amount == 0:
                        del lines[row][column:]
                        lines[row + 1 :] = [[] for _ in lines[row + 1 :]]
                index = csi.end()
                continue
            index += 2
            continue
        if char == "\r":
            column = 0
        elif char == "\n":
            row += 1
            column = 0
            while len(lines) <= row:
                lines.append([])
        elif char == "\b":
            column = max(0, column - 1)
        elif char >= " ":
            ensure()
            lines[row][column] = char
            column += 1
        index += 1
    return "\n".join("".join(line).rstrip() for line in lines)


PROMPT_MARKER = b"pa-prompt"
# Written by the in-pane reader once it holds stdin during a running turn.
LIVE_MARKER = b"pa-live"


def run_cli_in_pty(
    tmp_path: Path,
    *,
    replies: Sequence[tuple[bytes, bytes | None | Callable[..., None]]] = (
        (PROMPT_MARKER, b"exit\n"),
    ),
    extra_env: dict[str, str] | None = None,
    before_reply: Callable[[bytes], None] | None = None,
    width: int = 100,
    resize: tuple[int, int] | None = None,
    resize_delay: float = 0.5,
    reply_delay: float = 0.0,
    emulate_cpr: bool = False,
    deadline_seconds: float = 30,
    snapshot_path: Path | None = None,
    script_dir: Path | None = None,
    cwd: Path | None = None,
) -> tuple[str, bytes]:
    """Run the CLI under a PTY and send each reply when its marker appears."""
    repository = Path(__file__).resolve().parents[2]
    harness = tmp_path / "pty_cli_harness.py"
    harness.write_text(HARNESS, encoding="utf-8")
    workspace = tmp_path / "workspace"
    workspace.mkdir(exist_ok=True)

    environment = os.environ.copy()
    environment.update(
        {
            "PA_SRC": str(repository / "src"),
            "PA_DB": str(tmp_path / "memory.sqlite"),
            "PA_WORKSPACE": str(workspace),
            "HOME": str(tmp_path),
            "XDG_CONFIG_HOME": str(tmp_path / "config"),
            "PYTHONPATH": str(repository / "src"),
            "TERM": "xterm-256color",
        }
    )
    # Rich reads the exported size before the terminal's own size; leaving a
    # stale COLUMNS behind would ignore a mid-session resize.
    environment.pop("COLUMNS", None)
    environment.pop("LINES", None)
    if extra_env:
        environment.update(extra_env)
    environment.pop("NO_COLOR", None)
    environment.pop("PRIVATE_AGENT_ACCESSIBLE", None)

    master, slave = pty.openpty()
    fcntl.ioctl(
        master,
        termios.TIOCSWINSZ,
        struct.pack("HHHH", 30, width, 0, 0),
    )

    def _preexec() -> None:
        os.setsid()
        fcntl.ioctl(0, termios.TIOCSCTTY, 0)

    process = subprocess.Popen(
        [sys.executable, "-u", str(harness)],
        stdin=slave,
        stdout=slave,
        stderr=slave,
        cwd=Path(cwd) if cwd is not None else repository,
        env=environment,
        preexec_fn=_preexec,
    )
    os.close(slave)

    with contextlib.suppress(Exception):
        os.tcsetpgrp(master, process.pid)
    output = bytearray()
    pending = deque(replies)
    cursor = 0
    resized = False
    deadline = time.monotonic() + deadline_seconds

    def pump(duration: float) -> None:
        """Keep draining the PTY while waiting, so a full-screen redraw
        cannot block the child on a full terminal buffer."""
        end = time.monotonic() + duration
        while time.monotonic() < end:
            ready, _, _ = select.select([master], [], [], 0.05)
            if not ready:
                continue
            try:
                chunk = os.read(master, 4096)
            except OSError:
                return
            if not chunk:
                return
            output.extend(chunk)
            if emulate_cpr and b"\x1b[6n" in chunk:
                os.write(master, b"\x1b[30;1R")

    class _Driver:
        """Control surface handed to a scripted action while the CLI runs."""

        def write(self, data: bytes) -> None:
            os.write(master, data)

        def pump(self, duration: float) -> None:
            pump(duration)

        def wait_for(self, text: str, timeout: float = 10.0) -> bool:
            """Pump until the rendered screen shows ``text``."""
            local_deadline = time.monotonic() + timeout
            while True:
                if text in ansi_screen(bytes(output).decode("utf-8", "replace")):
                    return True
                if time.monotonic() >= local_deadline:
                    return False
                pump(0.1)

        def snapshot(self, name: str) -> Path:
            if script_dir is None:
                raise AssertionError("script_dir= is required to take a snapshot")
            path = script_dir / name
            path.write_bytes(bytes(output))
            return path

        def wait_until(self, predicate, timeout: float = 10.0) -> bool:
            """Pump until ``predicate(screen)`` is true for the rendered screen.

            A fixed sleep is not enough: the pane redraws asynchronously, so a
            snapshot taken too early can show a half-drawn frame on a busy
            runner.
            """
            local_deadline = time.monotonic() + timeout
            while True:
                screen = ansi_screen(bytes(output).decode("utf-8", "replace"))
                if predicate(screen):
                    return True
                if time.monotonic() >= local_deadline:
                    return False
                pump(0.1)

        def wait_for(self, text: str, timeout: float = 10.0) -> bool:
            """Pump until the rendered screen shows ``text``."""
            return self.wait_until(lambda screen: text in screen, timeout)

    def send_pending() -> None:
        nonlocal cursor, resized
        while pending:
            marker, reply = pending[0]
            found = output.find(marker, cursor)
            if found < 0:
                break
            if marker == PROMPT_MARKER and (
                b"pa-app-ready" not in output[found + len(marker) :]
            ):
                # The Rich fallback also draws ``You ›``.  Wait for the
                # prompt_toolkit frame's invisible ready marker so input is
                # not flushed before the application starts; a resize also
                # needs the frame painted first.  Blocking console questions
                # (doctor, consent) pause the app, so their marker is enough.
                break
            cursor = found + len(marker)
            if before_reply is not None:
                before_reply(marker)
            if resize is not None and not resized:
                rows, columns = resize
                fcntl.ioctl(
                    master,
                    termios.TIOCSWINSZ,
                    struct.pack("HHHH", rows, columns, 0, 0),
                )
                resized = True
                pump(resize_delay)
            if reply_delay:
                pump(reply_delay)
            if snapshot_path is not None:
                snapshot_path.write_bytes(bytes(output))
            if callable(reply):
                reply(_Driver())
            elif reply:
                os.write(master, reply)
            pending.popleft()

    try:
        while process.poll() is None:
            if time.monotonic() > deadline:
                process.kill()
                raise AssertionError(
                    "the CLI did not exit after the scripted replies:\n"
                    + output.decode("utf-8", "replace")
                )
            ready, _, _ = select.select([master], [], [], 0.1)
            if not ready:
                continue
            try:
                chunk = os.read(master, 4096)
            except OSError:
                break
            if not chunk:
                break
            output.extend(chunk)
            if emulate_cpr and b"\x1b[6n" in chunk:
                os.write(master, b"\x1b[30;1R")
            send_pending()
        while True:
            ready, _, _ = select.select([master], [], [], 0.2)
            if not ready:
                break
            try:
                chunk = os.read(master, 4096)
            except OSError:
                break
            if not chunk:
                break
            output.extend(chunk)
            send_pending()
    finally:
        os.close(master)
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)

    assert not pending, (
        "the CLI never reached one of the scripted prompts: "
        f"{[marker for marker, _reply in pending]}\n"
        + output.decode("utf-8", "replace")
    )
    return output.decode("utf-8", "replace"), bytes(output)


__all__ = [
    "HARNESS",
    "LIVE_MARKER",
    "PROMPT_MARKER",
    "ansi_screen",
    "plain_text",
    "run_cli_in_pty",
]
