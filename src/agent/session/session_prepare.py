"""Prepare phase for an interactive agent CLI session.

Extracted from ``src/agent/turn_executor.py`` as the first Step 14
extraction (``prepare_session``).  Behaviour is intentionally identical to
the previous inline block: it discovers local resources, opens memory, binds
the tool context and loads custom slash commands.
"""

from __future__ import annotations

import asyncio
from typing import Any


async def prepare_session(
    *,
    verbose_startup: bool = False,
    resume_session: str | None = None,
    continue_session: bool = False,
    non_interactive: bool = False,
    interactive: bool = True,
    input_provider=None,
    permission_mode: str | None = None,
) -> tuple[Any, ...] | None:
    """Run the prepare phase and return the unpacked session state.

    Returns ``None`` when startup was aborted (e.g. non-interactive
    terminal), otherwise a tuple of the locals consumed by the rest of
    ``_run_agent_cli_session``:

    ``(setup, memory, local_runtimes, isolation_warning, vectorstore,
    docs_input, is_rag_active, rag_signature, rag_last_check, rag_task,
    skills_folder_input, loaded_skills, custom_slash_commands, mode_label,
    session_id, network_consent_state, thinking_enabled, thinking_effort,
    permission_mode)``.
    """
    from .. import runtime as _rt

    setup = await _rt._prepare_session(
        verbose_startup=verbose_startup,
        resume_session=resume_session,
        continue_session=continue_session,
        non_interactive=non_interactive,
        interactive=interactive,
        input_provider=input_provider,
        permission_mode=permission_mode,
    )
    if setup is None:
        return None
    _tc = _rt.get_tool_context()
    _tc.interactive = interactive
    _rt.set_tool_context(_tc)
    custom_slash_commands = await asyncio.to_thread(
        _rt.load_custom_slash_commands, _rt.SandboxManager.get_root()
    )
    return (
        setup,
        setup.memory,
        setup.local_runtimes,
        setup.isolation_warning,
        setup.vectorstore,
        setup.docs_input,
        setup.is_rag_active,
        setup.rag_signature,
        setup.rag_last_check,
        setup.rag_task,
        setup.skills_folder_input,
        setup.loaded_skills,
        custom_slash_commands,
        setup.mode_label,
        setup.session_id,
        setup.network_consent_state,
        setup.thinking_enabled,
        setup.thinking_effort,
        setup.permission_mode,
    )
