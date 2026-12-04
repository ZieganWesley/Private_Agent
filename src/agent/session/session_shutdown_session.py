"""Shutdown-session phase for an interactive agent CLI session (Step 14).

Extracted from ``src/agent/turn_executor.py::run_agent_cli_async``.
"""

from __future__ import annotations

from typing import Any

from .. import runtime as _rt


async def shutdown_session(
    *,
    original_mcp_tools: set[str],
    original_workspace_root: Any = None,
) -> None:
    """Run the shutdown-session phase."""
    # Close any session surface an exit point, an exception or an abort
    # left open. Explicit closes have already run, so this is a no-op then.
    from ui.session_ui import close_active_sessions

    close_active_sessions()
    # Leave the full-screen surface before shutdown messages so cleanup
    # warnings and the final status print land in normal scrollback.
    from ui.chat_screen import active_chat_screen

    _screen = active_chat_screen()
    if _screen is not None:
        _screen.stop()
    # Erase any live status ribbon before shutdown messages and the final
    # Goodbye print, so the footer cannot outlive the session.
    from ui.status_bar import get_active_footer

    _footer = get_active_footer(_rt.console)
    if _footer is not None:
        _footer.stop()
    if _rt._ACTIVE_RAG_TASK is not None and not _rt._ACTIVE_RAG_TASK.done():
        _rt._ACTIVE_RAG_TASK.cancel()
        await _rt.asyncio.gather(_rt._ACTIVE_RAG_TASK, return_exceptions=True)
    _ACTIVE_RAG_TASK = None
    if _rt._TASK_LEASE_HEARTBEAT is not None:
        _rt._TASK_LEASE_HEARTBEAT.cancel()
        await _rt.asyncio.gather(_rt._TASK_LEASE_HEARTBEAT, return_exceptions=True)
        _TASK_LEASE_HEARTBEAT = None
    if _rt._ACTIVE_MEMORY is not None:
        try:
            active_task_id = _rt.get_tool_context().task_id
            if active_task_id:
                try:
                    task = _rt._ACTIVE_MEMORY.get_task(active_task_id)
                    if task and task["status"] == "active":
                        _rt._ACTIVE_MEMORY.set_task_status(
                            active_task_id,
                            "interrupted",
                            owner_id=_rt.get_tool_context().runtime_owner_id,
                        )
                except (ValueError, _rt.sqlite3.Error, OSError) as exc:
                    _rt.console.print(
                        "[warning][Shutdown warning] Could not persist the "
                        f"task interruption: {exc}[/warning]"
                    )
        except Exception as exc:  # noqa: BLE001 - shutdown must not raise while preparing close
            _rt.log_event(
                _rt.RUN_LOGGER,
                "memory.shutdown_failed",
                level=_rt.logging.ERROR,
                error_type=type(exc).__name__,
                exc_info=True,
            )
            _rt.console.print(
                f"[warning][Shutdown warning] Could not prepare SQLite memory close: {exc}[/warning]"
            )
    await _rt._discard_session_startup()
    for tool_name in set(_rt.MCP_TOOL_NAMES) - original_mcp_tools:
        _rt.AVAILABLE_TOOLS.pop(tool_name, None)
        _rt.MCP_TOOL_NAMES.discard(tool_name)
        _rt.MCP_TOOL_SOURCES.pop(tool_name, None)
        _rt.MCP_TOOL_TRANSPORTS.pop(tool_name, None)
    for tool_name in (
        "run_project_unit_tests",
        "checkpoint_code_task",
        "finalize_code_task",
    ):
        _rt.AVAILABLE_TOOLS.pop(tool_name, None)
    _tool_context = _rt.get_tool_context()
    _tool_context.skill_session_id = None
    _tool_context.task_session_id = None
    _tool_context.task_id = None
    _tool_context.code_task = None
    _rt.set_tool_context(_tool_context)
    if original_workspace_root is not None:
        _rt.SandboxManager.set_root(str(original_workspace_root))
    await _rt.close_outbound_http_clients()
    _rt.close_mcp_sandbox_dirs()
    _rt.clear_captured_images()
