"""Approved shell execution inside the configured OS sandbox."""

import contextlib
import logging
import os
import re
import shlex
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

from langchain_core.tools import tool

from config import SHELL_COMMAND_TIMEOUT
from sandbox import (
    SandboxManager,
    evaluate_shell_command,
    requires_shell_interpreter,
    shell_command_programs,
)

from . import _tool_invocation_approved, console, get_tool_context
from .schemas import (
    BackgroundProcessIdInput,
    ListBackgroundProcessesInput,
    RunShellInput,
    StartBackgroundProcessInput,
)

logger = logging.getLogger(__name__)

_SANDBOX_SHELL = "/bin/bash"
_SANDBOX_WORKSPACE = "/workspace"
_SHELL_CWD_LOCK = threading.RLock()
_SHELL_CWD = _SANDBOX_WORKSPACE


def _sandbox_network_allowed() -> bool:
    """Return whether the current sandboxed command may use the network."""
    code_task = None
    try:
        code_task = get_tool_context().code_task
    except Exception:  # noqa: BLE001 - tool context must never crash shell execution
        code_task = None
    if code_task is not None:
        return bool(getattr(code_task, "allow_network", False))
    try:
        return SandboxManager.is_network_allowed()
    except Exception:  # noqa: BLE001 - permission lookup must fail closed
        return False


def _workspace_path(sandbox_root: Path) -> str:
    """Return the directory sandboxed shells see as the workspace root."""
    import code_tasks

    return code_tasks.sandbox_workspace_path(sandbox_root)


def _current_shell_cwd(sandbox_root: Path) -> str:
    """Return the sandbox path used as the starting directory for shell calls."""
    global _SHELL_CWD
    workspace = _workspace_path(sandbox_root)
    with _SHELL_CWD_LOCK:
        candidate = _SHELL_CWD
    if not isinstance(candidate, str) or not candidate.startswith(workspace):
        candidate = workspace
    relative = candidate[len(workspace) :].lstrip("/")
    host_dir = sandbox_root / relative if relative else sandbox_root
    try:
        if not host_dir.is_dir():
            candidate = workspace
    except OSError:
        candidate = workspace
    with _SHELL_CWD_LOCK:
        _SHELL_CWD = candidate
    return candidate


def reset_shell_cwd() -> None:
    """Reset persisted shell state to the workspace root."""
    global _SHELL_CWD
    with _SHELL_CWD_LOCK:
        _SHELL_CWD = _SANDBOX_WORKSPACE


def _print_shell_safety_notice(command: str) -> None:
    """Show the sandbox limits and high-risk warning before running a command."""
    risk_notice = (
        " This command matches a high-risk pattern."
        if evaluate_shell_command(command)
        else ""
    )
    console.print(
        "[warning]Commands run in a Linux OS sandbox with "
        + (
            "network access enabled by the approved coding access level, "
            if _sandbox_network_allowed()
            else "network disabled, "
        )
        + f"workspace-only writes, and resource limits.{risk_notice}[/warning]"
    )


def _sandbox_shell_script(command: str, root: Path) -> str:
    logger.debug(
        "_sandbox_shell_script called with command length=" + str(len(command))
    )
    """Point host workspace paths in a shell script at the sandbox mount."""
    if _workspace_path(root) != _SANDBOX_WORKSPACE:
        return command
    host_root = re.escape(str(root.resolve()))
    return re.sub(rf"{host_root}(?=/|[\s;&|)'\"]|$)", _SANDBOX_WORKSPACE, command)


@tool(
    args_schema=RunShellInput,
    description="Run an approved command inside the configured OS-isolated workspace",
)
def run_shell_command(command: str, timeout: int | None = None) -> str:
    logger.debug("run_shell_command called with command length=" + str(len(command)))
    """Run an approved command inside the configured OS-isolated workspace.

    The command starts in the workspace root (mounted at /workspace), so use
    relative paths. Shell syntax such as `&&`, `|`, `;`, redirects, `cd` and
    `source` is supported.
    """
    try:
        command_args = shlex.split(command)
        if not command_args:
            return "Error: Command must not be empty."
        use_shell = requires_shell_interpreter(command)
        if not sys.stdin.isatty() and not _tool_invocation_approved.get():
            return (
                "Error: Shell execution requires an interactive terminal and explicit "
                "per-command approval; no command was run."
            )
        import code_tasks

        _print_shell_safety_notice(command)
        if not _tool_invocation_approved.get():
            return (
                "Error: Command execution requires explicit approval through the "
                "central permission policy; no command was run."
            )
        if get_tool_context().code_task is not None and "git" in (
            shell_command_programs(command)
        ):
            return (
                "Error: Use checkpoint_code_task for local code-task checkpoints; "
                "manual Git commands are disabled."
            )
        sandbox_root = (
            get_tool_context().code_task.root
            if get_tool_context().code_task is not None
            else SandboxManager.get_root()
        )
        if use_shell:
            shell_state_command = (
                f"cd {shlex.quote(_current_shell_cwd(sandbox_root))} && {command}"
            )
            shell_state_command = (
                f"{shell_state_command}; __pa_status=$?; "
                f"printf '\\n__PA_CWD__:%s\\n' \"$(pwd)\"; "
                f"exit $__pa_status"
            )
            command_args = [
                _SANDBOX_SHELL,
                "-c",
                _sandbox_shell_script(shell_state_command, sandbox_root),
            ]
        isolated_command, environment = code_tasks._isolated_command(
            command_args,
            sandbox_root,
            allow_network=_sandbox_network_allowed(),
        )
        effective_timeout = (
            SHELL_COMMAND_TIMEOUT
            if timeout is None
            else min(int(timeout), SHELL_COMMAND_TIMEOUT)
        )
        result = subprocess.run(
            isolated_command,
            shell=False,
            check=False,
            capture_output=True,
            text=True,
            timeout=effective_timeout,
            env=environment,
            cwd=str(sandbox_root),
        )
        stdout = result.stdout
        cwd_match = re.search(r"\n__PA_CWD__:(.+?)(?:\n|$)", stdout)
        if cwd_match:
            new_cwd = cwd_match.group(1).strip()
            workspace = _workspace_path(sandbox_root)
            if new_cwd.startswith(workspace):
                relative = new_cwd[len(workspace) :].lstrip("/")
                host_dir = sandbox_root / relative if relative else sandbox_root
                try:
                    if host_dir.is_dir():
                        with _SHELL_CWD_LOCK:
                            _SHELL_CWD = new_cwd
                except OSError:
                    pass
            stdout = re.sub(r"\n__PA_CWD__:[^\n]*", "", stdout, count=1)
        return f"Exit Code: {result.returncode}\nOutput:\n{stdout}{result.stderr}"
    except subprocess.TimeoutExpired:
        return f"Error: Command timed out after {effective_timeout} seconds."
    except RuntimeError as exc:
        return f"Execution blocked: {exc}"
    except (ValueError, OSError) as exc:
        return f"Execution failed: {exc}"


_BACKGROUND_PROCESS_LOCK = threading.RLock()
_BACKGROUND_PROCESSES: dict[str, dict] = {}
# Seconds a background group gets to exit after SIGTERM before SIGKILL.
_BACKGROUND_STOP_GRACE_SECONDS = 5.0
_BACKGROUND_MAX_PROCESSES = 8
_BACKGROUND_MAX_TRACKED = 50
_BACKGROUND_MAX_RUNTIME_SECONDS = 3600
_BACKGROUND_OUTPUT_TAIL_CHARS = 4000
_BACKGROUND_OUTPUT_MAX_AGE_SECONDS = 24 * 60 * 60


def cleanup_stale_background_outputs(
    max_age_seconds: int = _BACKGROUND_OUTPUT_MAX_AGE_SECONDS,
) -> int:
    """Remove old ``bg-*.log`` files left by earlier sessions."""
    active = {
        item.get("output_path")
        for item in _BACKGROUND_PROCESSES.values()
        if item.get("status") == "running"
    }
    cutoff = time.time() - max_age_seconds
    removed = 0
    try:
        entries = list(os.scandir(tempfile.gettempdir()))
    except OSError:
        return 0
    for entry in entries:
        if (
            not entry.name.startswith("bg-")
            or not entry.name.endswith(".log")
            or entry.path in active
            or not entry.is_file(follow_symlinks=False)
        ):
            continue
        try:
            if entry.stat(follow_symlinks=False).st_mtime > cutoff:
                continue
            os.unlink(entry.path)
        except OSError:
            continue
        removed += 1
    return removed


def _background_process_count() -> int:
    with _BACKGROUND_PROCESS_LOCK:
        _reap_background_processes()
        return sum(
            1 for item in _BACKGROUND_PROCESSES.values() if item["status"] == "running"
        )


def _close_background_output(item: dict) -> None:
    handle = item.get("stdout_handle")
    if handle is not None:
        with contextlib.suppress(OSError):
            handle.close()
        item["stdout_handle"] = None


def _cancel_background_timer(item: dict) -> None:
    timer = item.get("timer")
    if timer is not None:
        timer.cancel()
        item["timer"] = None


def _reap_background_processes() -> None:
    with _BACKGROUND_PROCESS_LOCK:
        for item in _BACKGROUND_PROCESSES.values():
            process = item["process"]
            if item["status"] == "running" and process.poll() is not None:
                item["status"] = "completed" if process.returncode == 0 else "failed"
                item["returncode"] = process.returncode
                item["ended_at"] = time.time()
                _cancel_background_timer(item)
                _close_background_output(item)


def _prune_background_history() -> None:
    """Drop the oldest finished records and their output files."""
    excess = len(_BACKGROUND_PROCESSES) - _BACKGROUND_MAX_TRACKED
    if excess <= 0:
        return
    finished = sorted(
        (
            item
            for item in _BACKGROUND_PROCESSES.values()
            if item["status"] != "running"
        ),
        key=lambda item: item.get("ended_at") or item.get("started_at") or 0,
    )
    for item in finished[:excess]:
        _BACKGROUND_PROCESSES.pop(item["process_id"], None)
        with contextlib.suppress(OSError):
            os.unlink(item["output_path"])


def _background_process_can_expire(item: dict) -> bool:
    """Return whether a tracked process may still be marked as timed out."""
    if item["status"] == "running":
        return True
    return item["status"] == "failed" and item.get("returncode") in (
        None,
        -signal.SIGTERM,
        -signal.SIGKILL,
    )


def _expire_background_process(process_id: str) -> None:
    """Stop a background process that reached its run-time limit."""
    with _BACKGROUND_PROCESS_LOCK:
        item = _BACKGROUND_PROCESSES.get(process_id)
        if item is None or not _background_process_can_expire(item):
            return
        process = item["process"]
    _stop_background_group(process)
    with _BACKGROUND_PROCESS_LOCK:
        item = _BACKGROUND_PROCESSES.get(process_id)
        if item is None or not _background_process_can_expire(item):
            return
        item["status"] = "timed_out"
        item["returncode"] = process.returncode
        item["ended_at"] = time.time()
        item["timer"] = None
        _close_background_output(item)


def _signal_background_group(pgid: int, sig: int) -> bool:
    """Signal a background process group, reporting whether it still exists."""
    try:
        os.killpg(pgid, sig)
    except ProcessLookupError:
        # The whole group is already gone; nothing left to signal.
        return False
    except PermissionError:
        logger.debug("Cannot signal background process group %s", pgid)
        return False
    return True


def _stop_background_group(process: subprocess.Popen) -> None:
    """Stop a background process and every process it spawned.

    Background commands start in their own session, so the direct child also
    leads a process group. Signalling only that child leaves the grandchildren
    it spawned running (and holding the output file open), so signal the group
    and escalate to SIGKILL when it outlives the grace period.
    """
    pgid = process.pid
    if process.poll() is not None:
        return
    if pgid <= 1 or pgid == os.getpgrp():
        # Defensive: a misconfigured launch must never signal our own group.
        process.terminate()
        try:
            process.wait(timeout=_BACKGROUND_STOP_GRACE_SECONDS)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=_BACKGROUND_STOP_GRACE_SECONDS)
        return
    _signal_background_group(pgid, signal.SIGTERM)
    with contextlib.suppress(subprocess.TimeoutExpired):
        process.wait(timeout=_BACKGROUND_STOP_GRACE_SECONDS)
    # The leader may have exited while children that ignored SIGTERM survived,
    # so kill the group rather than assuming the leader's exit was enough.
    _signal_background_group(pgid, signal.SIGKILL)
    with contextlib.suppress(subprocess.TimeoutExpired):
        process.wait(timeout=_BACKGROUND_STOP_GRACE_SECONDS)


def _read_background_output(
    item: dict, tail: int = _BACKGROUND_OUTPUT_TAIL_CHARS
) -> str:
    """Read only the tail of the output file, in bounded memory."""
    try:
        size = os.path.getsize(item["output_path"])
        with open(item["output_path"], "rb") as handle:
            if size > tail * 4:
                handle.seek(size - tail * 4)
            data = handle.read()
    except OSError as exc:
        return f"Output unavailable: {exc}"
    text = data.decode("utf-8", errors="replace")
    if len(text) > tail:
        return (
            text[-tail:] + f"\n[Output truncated: showing the last {tail} characters.]"
        )
    return text


@tool(args_schema=StartBackgroundProcessInput)
def start_background_process(command: str, timeout: int | None = None) -> str:
    """Start a shell command in the background and return a process id."""
    try:
        command_args = shlex.split(command)
        if not command_args:
            return "Error: Command must not be empty."
        if not sys.stdin.isatty() and not _tool_invocation_approved.get():
            return (
                "Error: Shell execution requires an interactive terminal and explicit "
                "per-command approval; no command was run."
            )
        import code_tasks

        if not _tool_invocation_approved.get():
            return (
                "Error: Command execution requires explicit approval through the "
                "central permission policy; no command was run."
            )
        _print_shell_safety_notice(command)
        if get_tool_context().code_task is not None and "git" in (
            shell_command_programs(command)
        ):
            return (
                "Error: Use checkpoint_code_task for local code-task checkpoints; "
                "manual Git commands are disabled."
            )
        if _background_process_count() >= _BACKGROUND_MAX_PROCESSES:
            return (
                f"Error: Background process limit reached ({_BACKGROUND_MAX_PROCESSES} "
                "running). Stop one with stop_background_process first."
            )
        use_shell = requires_shell_interpreter(command)
        sandbox_root = (
            get_tool_context().code_task.root
            if get_tool_context().code_task is not None
            else SandboxManager.get_root()
        )
        launch_args = command_args
        if use_shell:
            launch_command = (
                f"cd {shlex.quote(_current_shell_cwd(sandbox_root))} && {command}"
            )
            launch_args = [
                _SANDBOX_SHELL,
                "-c",
                _sandbox_shell_script(launch_command, sandbox_root),
            ]
        isolated_command, environment = code_tasks._isolated_command(
            launch_args,
            sandbox_root,
            allow_network=_sandbox_network_allowed(),
        )
        effective_timeout = (
            SHELL_COMMAND_TIMEOUT
            if timeout is None
            else max(1, min(int(timeout), _BACKGROUND_MAX_RUNTIME_SECONDS))
        )
        process_id = uuid.uuid4().hex[:12]
        output_handle = tempfile.NamedTemporaryFile(  # noqa: SIM115
            mode="w+", delete=False, prefix=f"bg-{process_id}-", suffix=".log"
        )
        output_path = output_handle.name
        output_handle.close()
        stdout_handle = open(output_path, "a", encoding="utf-8")  # noqa: SIM115
        process = subprocess.Popen(
            isolated_command,
            stdout=stdout_handle,
            stderr=subprocess.STDOUT,
            text=True,
            env=environment,
            cwd=str(sandbox_root),
            start_new_session=True,
        )
        started_at = time.time()
        timer = threading.Timer(
            effective_timeout, _expire_background_process, args=(process_id,)
        )
        timer.daemon = True
        with _BACKGROUND_PROCESS_LOCK:
            _BACKGROUND_PROCESSES[process_id] = {
                "process_id": process_id,
                "pid": process.pid,
                "command": command,
                "process": process,
                "started_at": started_at,
                "status": "running",
                "returncode": None,
                "output_path": output_path,
                "stdout_handle": stdout_handle,
                "ended_at": None,
                "timeout": effective_timeout,
                "timer": timer,
            }
            timer.start()
            _prune_background_history()
        running = _background_process_count()
        return (
            f"Started background process {process_id} (pid {process.pid}). "
            f"Running background processes: {running}. "
            f"Stops after {effective_timeout} seconds."
        )
    except (OSError, ValueError, RuntimeError) as exc:
        return f"Error starting background process: {exc}"


@tool(args_schema=BackgroundProcessIdInput)
def get_background_process_status(process_id: str) -> str:
    """Return the status and recent output for a background process."""
    with _BACKGROUND_PROCESS_LOCK:
        _reap_background_processes()
        item = _BACKGROUND_PROCESSES.get(process_id)
        if item is None:
            return f"Error: Unknown background process '{process_id}'."
        status = item["status"]
        returncode = item["returncode"]
        output = _read_background_output(item)
        running = _background_process_count()
    return (
        f"Process {process_id}: status={status}, pid={item['pid']}, "
        f"returncode={returncode}, running_background_processes={running}.\n"
        f"Recent output:\n{output}"
    )


@tool(args_schema=BackgroundProcessIdInput)
def stop_background_process(process_id: str) -> str:
    """Stop a running background process."""
    with _BACKGROUND_PROCESS_LOCK:
        _reap_background_processes()
        item = _BACKGROUND_PROCESSES.get(process_id)
        if item is None:
            return f"Error: Unknown background process '{process_id}'."
        if item["status"] in ("completed", "failed", "timed_out"):
            return (
                f"Background process {process_id} already finished "
                f"(status={item['status']}, returncode={item['returncode']})."
            )
        if item["status"] == "stopped":
            return f"Background process {process_id} was already stopped."
        if item["status"] != "running":
            return (
                f"Background process {process_id} is not running "
                f"(status={item['status']})."
            )
        process = item["process"]
        _cancel_background_timer(item)
        _stop_background_group(process)
        item["status"] = "stopped"
        item["returncode"] = process.returncode
        item["ended_at"] = time.time()
        _close_background_output(item)
        _reap_background_processes()
        running = _background_process_count()
    return f"Stopped background process {process_id}. Running background processes: {running}."


@tool(args_schema=ListBackgroundProcessesInput)
def list_background_processes() -> str:
    """List tracked background processes and how many are running."""
    with _BACKGROUND_PROCESS_LOCK:
        _reap_background_processes()
        items = list(_BACKGROUND_PROCESSES.values())
        running = sum(1 for item in items if item["status"] == "running")
    if not items:
        return "No background processes are tracked. Running: 0."
    lines = [f"Background processes: {len(items)} total, {running} running."]
    for item in items:
        lines.append(
            f"- {item['process_id']} (pid {item['pid']}): {item['status']} - {item['command']}"
        )
    return "\n".join(lines)


def background_process_indicator() -> str:
    """Return a compact status indicator for running background processes."""
    return f"background_processes={_background_process_count()}"
