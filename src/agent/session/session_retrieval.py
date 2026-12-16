"""Knowledge-base refresh and retrieval for the run-turns phase.

Extracted from ``src/agent/session/session_run_turns.py``. Both helpers keep
the original behaviour: they report through the session UI, log failures with
a reference id, and never raise into the turn.
"""

from __future__ import annotations

from typing import Any


async def refresh_knowledge_base_if_stale(
    *,
    vectorstore: Any,
    docs_input: str,
    rag_signature: Any,
    rag_last_check: float,
    session_ui: Any,
) -> tuple[Any, Any, float]:
    """Refresh the local knowledge index when the documents changed."""
    from .. import runtime as _rt

    if not (
        vectorstore
        and docs_input
        and _rt.RAG_AUTO_REFRESH_SECONDS
        and _rt.time.monotonic() - rag_last_check >= _rt.RAG_AUTO_REFRESH_SECONDS
    ):
        return vectorstore, rag_signature, rag_last_check
    rag_last_check = _rt.time.monotonic()
    try:
        current_signature = await _rt.asyncio.to_thread(
            _rt.knowledge_base_signature, docs_input
        )
        if current_signature != rag_signature:
            session_ui.print(
                "[info][RAG][/info] Knowledge-base changes detected; "
                "updating the index..."
            )
            refresh_started = _rt.time.monotonic()
            try:
                from ui.spinner import motion_reduced
                from ui.states import loading_state

                if motion_reduced():
                    session_ui.print(
                        loading_state("Refreshing local knowledge index...")
                    )
                    status_ctx = None
                else:
                    status_ctx = _rt.console.status(
                        "[bold info]Refreshing local knowledge index...[/bold info]"
                    )
            except AttributeError, TypeError, ValueError:
                status_ctx = None
            if status_ctx is not None:
                with status_ctx:
                    refreshed = await _rt.asyncio.to_thread(
                        _rt.initialize_knowledge_base,
                        docs_input,
                        index_path=_rt.RAG_INDEX_PATH,
                    )
            else:
                refreshed = await _rt.asyncio.to_thread(
                    _rt.initialize_knowledge_base,
                    docs_input,
                    index_path=_rt.RAG_INDEX_PATH,
                )
            refresh_elapsed = _rt.time.monotonic() - refresh_started
            if refresh_elapsed >= 2:
                session_ui.print(
                    f"[dim][Completed][/dim] RAG refresh in {refresh_elapsed:.1f}s."
                )
            if refreshed is not None:
                vectorstore = refreshed
                rag_signature = current_signature
                session_ui.print("[success][RAG][/success] Index updated.")
            else:
                session_ui.print(
                    "[warning][RAG] Update failed; keeping the "
                    "previous index.[/warning]"
                )
    except Exception as exc:  # noqa: BLE001 - reindex failures come from Chroma/embeddings; keep the old index
        reference_id = _rt.uuid.uuid4().hex[:8]
        session_ui.print(
            f"[warning][RAG] Auto-update skipped "
            f"({type(exc).__name__}; reference {reference_id}). "
            "Check the configured documents path and retry "
            "through `/maintenance` → `rag reindex`.[/warning]"
        )
        _rt.log_event(
            _rt.RUN_LOGGER,
            "rag.refresh_failed",
            level=_rt.logging.ERROR,
            reference_id=reference_id,
            error_type=type(exc).__name__,
            exc_info=True,
        )
    return vectorstore, rag_signature, rag_last_check


async def gather_rag_context(
    *,
    vectorstore: Any,
    user_input: str,
    include_coding_guidance: bool,
    context_allocation: Any,
    session_ui: Any,
) -> tuple[str, list[str]]:
    """Search the local index for this request; failures yield no context."""
    from .. import runtime as _rt

    context_text = ""
    retrieved_citations: list[str] = []
    rag_search_started = _rt.time.monotonic()
    try:
        try:
            from ui.spinner import motion_reduced
            from ui.states import loading_state

            if motion_reduced():
                session_ui.print(loading_state("Searching local knowledge..."))
                status_ctx = None
            else:
                status_ctx = _rt.console.status(
                    "[bold info]Searching local knowledge...[/bold info]"
                )
        except AttributeError, TypeError, ValueError:
            status_ctx = None
        if status_ctx is not None:
            with status_ctx:
                _rag_budget = _rt.rag_budget_for(context_allocation)
                relevant_docs = await _rt._retrieve_rag_documents(
                    vectorstore,
                    user_input,
                    include_coding_guidance=include_coding_guidance,
                    budget_tokens=_rag_budget,
                )
        else:
            _rag_budget = _rt.rag_budget_for(context_allocation)
            relevant_docs = await _rt._retrieve_rag_documents(
                vectorstore,
                user_input,
                include_coding_guidance=include_coding_guidance,
                budget_tokens=_rag_budget,
            )
        rag_search_elapsed = _rt.time.monotonic() - rag_search_started
        if rag_search_elapsed >= 2:
            session_ui.print(
                f"[dim][Completed][/dim] Local search in {rag_search_elapsed:.1f}s."
            )
        if relevant_docs:
            context_text, relevant_docs = _rt.build_rag_context(
                relevant_docs, _rag_budget
            )
            retrieved_citations = _rt.format_retrieved_citations(relevant_docs)
            session_ui.print(
                f"[info][RAG State][/info] Retrieved {len(relevant_docs)} document/episodic chunks."
            )
        elif _rt.RAG_DOCUMENTS_ONLY:
            context_text = "No relevant documents were found. Answer that the information is not in the provided documents."
    except Exception as exc:  # noqa: BLE001 - retrieval failures come from Chroma/embeddings; use no context
        reference_id = _rt.uuid.uuid4().hex[:8]
        session_ui.print(
            "[warning][RAG][/warning] Local search failed; "
            "continuing without retrieved documents "
            f"(reference {reference_id}). Check the local index "
            "and configured embedding runtime."
        )
        _rt.log_event(
            _rt.RUN_LOGGER,
            "rag.search_failed",
            level=_rt.logging.ERROR,
            reference_id=reference_id,
            error_type=type(exc).__name__,
            exc_info=True,
        )
    finally:
        _rt.log_event(
            _rt.RUN_LOGGER,
            "rag.search_finished",
            elapsed_seconds=round(
                _rt.time.monotonic() - rag_search_started,
                3,
            ),
        )
    return context_text, retrieved_citations
