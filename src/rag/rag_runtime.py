"""Apply the RAG state produced during provider selection.

Keeping this small transition out of the session loop lets the runtime guard
tests continue to enforce the post-split size budget while preserving the
existing background-index and failure semantics.
"""

from __future__ import annotations

import contextlib
import time
import uuid
from typing import Any


async def finalize_rag_selection(
    selection: Any,
    rag_task: Any,
    docs_input: str,
    console: Any,
    session_info: dict[str, Any],
    knowledge_base_signature: Any,
    vectorstore: Any,
    is_rag_active: bool,
    rag_signature: Any,
    rag_last_check: float,
) -> tuple[Any, bool, Any, float, Any]:
    """Resolve a selection's RAG state and await any background index task."""
    if selection.rag_state is not None:
        vectorstore, is_rag_active, rag_signature, rag_last_check, rag_task = (
            selection.rag_state
        )
    if rag_task is not None:
        try:
            if not rag_task.done():
                try:
                    from ui.spinner import motion_reduced
                    from ui.states import loading_state

                    if motion_reduced():
                        console.print(loading_state("Finishing RAG index..."))
                        status_ctx = None
                    else:
                        status_ctx = console.status(
                            "[bold info]Finishing RAG index...[/bold info]"
                        )
                except AttributeError, TypeError, ValueError:
                    status_ctx = None
                if status_ctx is not None:
                    with status_ctx:
                        vectorstore = await rag_task
                else:
                    vectorstore = await rag_task
            else:
                vectorstore = rag_task.result()
        except Exception as exc:  # noqa: BLE001 - keep startup working without RAG
            vectorstore = None
            reference_id = uuid.uuid4().hex[:8]
            console.print(
                f"[warning][RAG warning] Knowledge base is unavailable; continuing "
                f"without RAG ({type(exc).__name__}; reference {reference_id}).[/warning]"
            )
        is_rag_active = vectorstore is not None
        rag_signature = knowledge_base_signature(docs_input) if is_rag_active else None
        rag_last_check = time.monotonic()
        with contextlib.suppress(Exception):  # best effort
            session_info["Local RAG"] = "active" if is_rag_active else "off"
    return vectorstore, is_rag_active, rag_signature, rag_last_check, rag_task


__all__ = ["finalize_rag_selection"]
