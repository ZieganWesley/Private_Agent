"""Model invocation with budget enforcement, retries and streaming output."""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import logging
import time
import uuid
from collections.abc import AsyncIterator, Callable
from typing import Any

from langchain_core.messages import AIMessage, AIMessageChunk
from rich.panel import Panel
from rich.text import Text

from config import STREAMING_OUTPUT, VERBOSE_TIMINGS, VISIBLE_REASONING
from ui.failure_panel import model_failure_panel
from ui.markdown_view import MarkdownStream
from ui.markup import assistant_header, reasoning_header, sanitize_terminal_text
from ui.status_bar import get_active_footer
from ui.turn import GenerationStats
from utils.run_logging import RUN_LOGGER, log_event

from .console import console, resolve_style
from .messages import normalize_system_messages
from .prompts import token_count as _token_count
from .session.session_state import SESSION_STATS as _SESSION_STATS
from .status import (
    LOADING,
    PROCESSING,
    THINKING,
    StatusIndicator,
    processing_message,
    reasoning_text,
    thinking_message,
    waiting_message,
)


def _supports_async_streaming(model: Any) -> bool:
    stream_method = getattr(model, "astream", None)
    return (
        STREAMING_OUTPUT
        and callable(stream_method)
        and inspect.isasyncgenfunction(stream_method)
    )


def _visible_chunk_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            block if isinstance(block, str) else block.get("text", "")
            for block in content
            if isinstance(block, str)
            or (
                isinstance(block, dict)
                and block.get("type") == "text"
                and isinstance(block.get("text", ""), str)
            )
        )
    return ""


def _visible_reasoning_summary(response: Any) -> str:
    """Return only an explicitly labeled summary, never raw reasoning tokens."""
    candidates = [
        getattr(response, "additional_kwargs", None),
        getattr(response, "response_metadata", None),
    ]
    for metadata in candidates:
        if not isinstance(metadata, dict):
            continue
        summary = metadata.get("reasoning_summary")
        if isinstance(summary, str) and summary.strip():
            return summary.strip()[:2000]
    return ""


def _model_response_is_empty(response: Any) -> bool:
    """Return whether a model response has neither visible content nor tool calls."""
    if response is None:
        return True
    content = _visible_chunk_text(getattr(response, "content", ""))
    return not content.strip() and not getattr(response, "tool_calls", None)


def _display_generation_rate(
    response: Any,
    elapsed: float,
    *,
    first_token_at: float | None = None,
    started: float | None = None,
) -> GenerationStats | None:
    """Compute model output throughput, preferring provider token usage.

    Returns a :class:`GenerationStats` (or ``None`` when there is nothing to
    report). The ``[Generation]`` line is only printed when ``verbose_timings``
    is enabled, so it no longer clutters the normal turn flow.
    """
    usage = getattr(response, "usage_metadata", None)
    if not isinstance(usage, dict):
        usage = {}
    output_tokens = usage.get("output_tokens")
    source = "model-reported"
    estimated = False
    if (
        not isinstance(output_tokens, int)
        or isinstance(output_tokens, bool)
        or output_tokens < 0
    ):
        metadata = getattr(response, "response_metadata", None)
        metadata = metadata if isinstance(metadata, dict) else {}
        usage = metadata.get("token_usage", metadata.get("usage", {}))
        usage = usage if isinstance(usage, dict) else {}
        output_tokens = usage.get("completion_tokens", usage.get("output_tokens"))
    if (
        not isinstance(output_tokens, int)
        or isinstance(output_tokens, bool)
        or output_tokens < 0
    ):
        output_tokens = _token_count(
            _visible_chunk_text(getattr(response, "content", ""))
        )
        source = "estimated visible"
        estimated = True
    if output_tokens <= 0:
        return None
    ttft = 0.0
    if first_token_at is not None and started is not None:
        ttft = max(0.0, first_token_at - started)
    stats = GenerationStats(
        output_tokens=output_tokens,
        estimated=estimated,
        first_token_seconds=ttft,
        last_token_seconds=elapsed,
    )
    if VERBOSE_TIMINGS:
        safe_elapsed = max(elapsed, 0.001)
        console.print(
            f"[dim][Generation][/dim] {output_tokens} {source} output tokens "
            f"in {elapsed:.2f}s ({output_tokens / safe_elapsed:.1f} tokens/s)"
        )
    return stats


def _display_visible_reasoning(response: Any) -> None:
    if not VISIBLE_REASONING:
        return
    summary = _visible_reasoning_summary(response)
    if summary:
        console.print(
            Panel(
                Text(sanitize_terminal_text(summary)),
                title=Text("Model rationale summary"),
                border_style=resolve_style("accent_alt"),
            )
        )


async def _run_with_cancel(
    awaitable: Any,
    *,
    timeout: float,
    cancel_event: asyncio.Event | None,
) -> tuple[Any, bool]:
    """Await a task or cancel it promptly; return (result, interrupted)."""
    task = asyncio.ensure_future(awaitable)
    if cancel_event is None:
        return await asyncio.wait_for(task, timeout=timeout), False
    cancel_task = asyncio.create_task(cancel_event.wait())
    try:
        done, _ = await asyncio.wait(
            {task, cancel_task},
            timeout=timeout,
            return_when=asyncio.FIRST_COMPLETED,
        )
    except BaseException:  # noqa: BLE001 - cancellation must still close both tasks
        task.cancel()
        cancel_task.cancel()
        raise
    if task in done:
        cancel_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await cancel_task
        return task.result(), False
    if cancel_task in done:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        return None, True
    task.cancel()
    cancel_task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    with contextlib.suppress(asyncio.CancelledError):
        await cancel_task
    raise TimeoutError("Model invocation deadline reached.")


def _interrupted_response(partial_text: str = "") -> AIMessageChunk:
    suffix = "\n\n[interrupted by user]" if partial_text else "[interrupted by user]"
    return AIMessageChunk(
        content=f"{partial_text}{suffix}",
        additional_kwargs={"interrupted": True},
    )


async def _invoke_with_budget(
    model: Any,
    messages: list,
    deadline: float,
    *,
    model_name: str = "model",
    status_message: str = "Processing model response...",
    local_model: bool = False,
    first_local_turn: bool = True,
    context_usage: tuple[int, int] | None = None,
    cancel_event: asyncio.Event | None = None,
):
    """Invoke a model within the task deadline, streaming text when supported."""
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("Agent task time budget exhausted before model invocation.")
    started = time.monotonic()
    _call_recorded = False

    def _record_call_once(response: Any) -> None:
        """Account for one model call however many attempts it took.

        Recording the empty first attempt and the retry counted the same turn
        twice, and the retry's elapsed time already spanned both attempts, so
        the session reported roughly double the wall clock. The final outcome
        is the one that matters: it carries the tokens the user received.
        """
        nonlocal _call_recorded
        if _call_recorded:
            return
        _call_recorded = True
        _SESSION_STATS.record_model_call(
            messages,
            response if response is not None else AIMessageChunk(content=""),
            time.monotonic() - started,
            model_name,
        )

    stream_method: Callable[[list], AsyncIterator[Any]] | None = getattr(
        model, "astream", None
    )
    if _supports_async_streaming(model) and stream_method is not None:
        _loading_phase = local_model and first_local_turn
        indicator = StatusIndicator(
            (
                waiting_message(model_name, local_model=True)
                if _loading_phase
                else processing_message(model_name)
            )
            if local_model
            else processing_message(model_name),
            phase=(LOADING if _loading_phase else PROCESSING),
            context_usage=context_usage,
        ).start()
        _paused_footer: dict[str, Any] = {"footer": None}
        partial: dict[str, Any] = {"text": ""}

        def _pause_footer() -> None:
            footer = get_active_footer(console)
            if footer is not None and getattr(footer, "started", False):
                footer.stop()
                _paused_footer["footer"] = footer

        def _resume_footer() -> None:
            footer = _paused_footer.get("footer")
            if footer is not None:
                with contextlib.suppress(Exception):  # noqa: BLE001 - best effort
                    footer.start()
                with contextlib.suppress(Exception):  # noqa: BLE001 - best effort
                    footer.update()
                _paused_footer["footer"] = None

        try:
            from ui.chat_screen import active_chat_screen

            screen = active_chat_screen()
        except Exception:  # noqa: BLE001 - best effort
            screen = None

        async def collect_stream():
            aggregate = None
            first_token_at = None
            emitted_header = False
            reasoning_open = False
            streamed_text = ""
            stream: MarkdownStream | None = None
            try:
                async for chunk in stream_method(messages):
                    aggregate = chunk if aggregate is None else aggregate + chunk
                    reasoning = reasoning_text(chunk)
                    text = _visible_chunk_text(getattr(chunk, "content", ""))
                    if reasoning:
                        if VISIBLE_REASONING:
                            indicator.stop()
                            _pause_footer()
                            safe_reasoning = sanitize_terminal_text(reasoning)
                            if screen is not None:
                                if not reasoning_open:
                                    screen.append(
                                        Text(
                                            reasoning_header(model_name),
                                            style=resolve_style("muted"),
                                        )
                                    )
                                    reasoning_open = True
                                screen.append(Text(safe_reasoning, style="dim"))
                            else:
                                if not reasoning_open:
                                    console.print(
                                        reasoning_header(model_name),
                                        end="",
                                    )
                                    reasoning_open = True
                                console.print(
                                    safe_reasoning,
                                    end="",
                                    style="dim",
                                    markup=False,
                                    highlight=False,
                                    soft_wrap=True,
                                )
                        elif indicator.active and indicator.phase != THINKING:
                            indicator.update(
                                phase=THINKING,
                                message=thinking_message(model_name),
                            )
                    if text:
                        text = sanitize_terminal_text(text)
                        if first_token_at is None:
                            first_token_at = time.monotonic()
                        indicator.stop()
                        _pause_footer()
                        if reasoning_open and screen is None:
                            console.print()
                        reasoning_open = False
                        streamed_text += text
                        partial["text"] = streamed_text
                        if screen is not None:
                            if not emitted_header:
                                screen.begin_assistant_stream(model_name)
                                emitted_header = True
                            screen.set_streaming_text(streamed_text)
                        else:
                            if not emitted_header:
                                console.print(
                                    assistant_header(model_name),
                                    end="",
                                )
                                emitted_header = True
                            if stream is None:
                                stream = MarkdownStream(console)
                            stream.update(text)
            finally:
                if stream is not None:
                    stream.stop()
                indicator.stop()
                if screen is not None:
                    screen.commit_assistant_stream()
                elif reasoning_open or emitted_header:
                    console.print()
                _resume_footer()
            return aggregate, first_token_at

        try:
            result, interrupted = await _run_with_cancel(
                collect_stream(),
                timeout=remaining,
                cancel_event=cancel_event,
            )
            if interrupted:
                return _interrupted_response(partial.get("text", ""))
            aggregate, first_token_at = result
            if _model_response_is_empty(aggregate):
                log_event(
                    RUN_LOGGER,
                    "model.stream.empty_retry_started",
                    level=logging.WARNING,
                    model=model_name,
                )
                retry_remaining = deadline - time.monotonic()
                retry_method = getattr(model, "ainvoke", None)
                if retry_remaining <= 0 or not callable(retry_method):
                    log_event(
                        RUN_LOGGER,
                        "model.stream.empty_retry_unavailable",
                        level=logging.WARNING,
                        model=model_name,
                    )
                    _record_call_once(aggregate)
                    return AIMessageChunk(
                        content=(
                            "The model returned no response after an automatic "
                            "retry. Please try the request again in this session."
                        )
                    )
                try:
                    retry_response = retry_method(messages)
                    if not inspect.isawaitable(retry_response):
                        log_event(
                            RUN_LOGGER,
                            "model.stream.empty_retry_unavailable",
                            level=logging.WARNING,
                            model=model_name,
                            reason="retry_not_awaitable",
                        )
                        _record_call_once(aggregate)
                        return AIMessageChunk(
                            content=(
                                "The model could not retry this response. "
                                "Please try again in this session."
                            )
                        )
                    aggregate, retry_interrupted = await _run_with_cancel(
                        retry_response,
                        timeout=retry_remaining,
                        cancel_event=cancel_event,
                    )
                    if retry_interrupted:
                        return _interrupted_response(partial.get("text", ""))
                except (ValueError, OSError) as retry_error:
                    log_event(
                        RUN_LOGGER,
                        "model.stream.empty_retry_failed",
                        level=logging.ERROR,
                        model=model_name,
                        error_type=type(retry_error).__name__,
                        exc_info=True,
                    )
                    _record_call_once(aggregate)
                    return AIMessageChunk(
                        content=(
                            "The model did not return a response after an "
                            "automatic retry. Please try again; this session "
                            "remains available."
                        )
                    )
                if _model_response_is_empty(aggregate):
                    _record_call_once(aggregate)
                    log_event(
                        RUN_LOGGER,
                        "model.stream.empty_retry_returned_empty",
                        level=logging.WARNING,
                        model=model_name,
                    )
                    return AIMessageChunk(
                        content=(
                            "The model returned an empty response twice. "
                            "Please try rephrasing or retrying in this session."
                        )
                    )
                # A non-streaming retry exposes no per-token timing, so its
                # arrival is the only observable bound on the first token.
                # Leaving this None made the stats claim an instant first
                # token and dropped the measurement from the run log.
                first_token_at = time.monotonic()
            elapsed = time.monotonic() - started
            _display_visible_reasoning(aggregate)
            _stats = _display_generation_rate(
                aggregate, elapsed, first_token_at=first_token_at, started=started
            )
            if (
                local_model
                and first_token_at is not None
                and (first_token_at - started) > 2.0
            ):
                _SESSION_STATS.suspected_cold_loads += 1
            if aggregate is not None and _stats is not None:
                with contextlib.suppress(AttributeError, TypeError):
                    aggregate.generation_stats = _stats
            _record_call_once(aggregate)
            log_event(
                RUN_LOGGER,
                "model.invoke.completed",
                mode="stream_or_retry",
                model=model_name,
                elapsed_seconds=round(elapsed, 3),
                first_token_seconds=(
                    round(first_token_at - started, 3)
                    if first_token_at is not None
                    else None
                ),
            )
            return aggregate if aggregate is not None else AIMessageChunk(content="")
        except TimeoutError:
            log_event(
                RUN_LOGGER,
                "model.invoke.timeout",
                level=logging.WARNING,
                mode="stream",
                model=model_name,
                elapsed_seconds=round(time.monotonic() - started, 3),
                exc_info=True,
            )
            raise
        except ValueError, OSError:
            log_event(
                RUN_LOGGER,
                "model.invoke.failed",
                level=logging.ERROR,
                mode="stream",
                model=model_name,
                elapsed_seconds=round(time.monotonic() - started, 3),
                exc_info=True,
            )
            raise

    try:
        response, interrupted = await _run_with_cancel(
            model.ainvoke(messages),
            timeout=remaining,
            cancel_event=cancel_event,
        )
        if interrupted:
            return _interrupted_response()
    except ValueError, OSError:
        log_event(
            RUN_LOGGER,
            "model.invoke.failed",
            level=logging.ERROR,
            mode="invoke",
            model=model_name,
            elapsed_seconds=round(time.monotonic() - started, 3),
            exc_info=True,
        )
        raise
    if _model_response_is_empty(response):
        log_event(
            RUN_LOGGER,
            "model.invoke.empty_retry_started",
            level=logging.WARNING,
            model=model_name,
        )
        retry_remaining = deadline - time.monotonic()
        if retry_remaining <= 0:
            _record_call_once(response)
            return AIMessage(
                content=(
                    "The model returned no response. The turn budget expired "
                    "before an automatic retry could start."
                )
            )
        try:
            response = await asyncio.wait_for(
                model.ainvoke(messages),
                timeout=retry_remaining,
            )
        except (ValueError, OSError) as retry_error:
            log_event(
                RUN_LOGGER,
                "model.invoke.empty_retry_failed",
                level=logging.ERROR,
                model=model_name,
                error_type=type(retry_error).__name__,
                exc_info=True,
            )
            _record_call_once(response)
            return AIMessage(
                content=(
                    "The model did not return a response after an automatic "
                    "retry. Please try again; this session remains available."
                )
            )
        if _model_response_is_empty(response):
            _record_call_once(response)
            log_event(
                RUN_LOGGER,
                "model.invoke.empty_retry_returned_empty",
                level=logging.WARNING,
                model=model_name,
            )
            return AIMessage(
                content=(
                    "The model returned an empty response twice. Please try "
                    "rephrasing or retrying in this session."
                )
            )
    elapsed = time.monotonic() - started
    _display_visible_reasoning(response)
    _stats = _display_generation_rate(response, elapsed)
    if local_model and elapsed > 2.0:
        _SESSION_STATS.suspected_cold_loads += 1
    if _stats is not None:
        with contextlib.suppress(AttributeError, TypeError):
            response.generation_stats = _stats
    _record_call_once(response)
    log_event(
        RUN_LOGGER,
        "model.invoke.completed",
        mode="invoke",
        model=model_name,
        elapsed_seconds=round(elapsed, 3),
    )
    return response


def _report_model_failure(exc: BaseException, *, model_name: str | None) -> None:
    """Log a model failure and show one actionable panel.

    Only the exception type reaches the screen; the message may contain
    endpoint details, so it stays in the run log.
    """
    reference_id = uuid.uuid4().hex[:8]
    log_event(
        RUN_LOGGER,
        "ui.model_operation_failed",
        level=logging.ERROR,
        reference_id=reference_id,
        model=model_name,
        error_type=type(exc).__name__,
    )
    console.print(
        model_failure_panel(
            "The request did not complete. This session is still open and "
            "accepts another turn.",
            reference_id=reference_id,
            model_name=model_name,
            error_type=type(exc).__name__,
            hints=(
                "`/retry` resends the previous request; `switch` picks another "
                "provider. The reference above identifies this failure in the log.",
            ),
        )
    )


async def _invoke_with_status(
    model: Any,
    messages: list,
    deadline: float,
    *,
    model_name: str,
    status_message: str,
    local_model: bool = False,
    first_local_turn: bool = True,
    thinking_enabled: bool = False,
    context_usage: tuple[int, int] | None = None,
    cancel_event: asyncio.Event | None = None,
):
    """Show operation progress and report elapsed time for slow model calls."""
    started = time.monotonic()
    # Strict local chat templates (Qwen3.5+) reject any system message outside
    # the single leading system block, so normalize once at the request boundary.
    messages = normalize_system_messages(messages)
    if _supports_async_streaming(model):
        try:
            response = await _invoke_with_budget(
                model,
                messages,
                deadline,
                model_name=model_name,
                status_message=status_message,
                local_model=local_model,
                first_local_turn=first_local_turn,
                context_usage=context_usage,
                cancel_event=cancel_event,
            )
        except (ValueError, OSError, RuntimeError) as exc:
            _report_model_failure(exc, model_name=model_name)
            raise
    else:
        _loading_phase = local_model and first_local_turn
        phase = (
            THINKING
            if thinking_enabled
            else (LOADING if _loading_phase else PROCESSING)
        )
        message = (
            thinking_message(model_name)
            if thinking_enabled
            else (
                waiting_message(model_name, local_model=True)
                if _loading_phase
                else processing_message(model_name)
            )
            if local_model
            else processing_message(model_name)
        )
        try:
            with StatusIndicator(message, phase=phase, context_usage=context_usage):
                response = await _invoke_with_budget(
                    model,
                    messages,
                    deadline,
                    model_name=model_name,
                    local_model=local_model,
                    first_local_turn=first_local_turn,
                    cancel_event=cancel_event,
                )
        except (ValueError, OSError, RuntimeError) as exc:
            _report_model_failure(exc, model_name=model_name)
            raise
    elapsed = time.monotonic() - started
    if elapsed >= 2 and VERBOSE_TIMINGS:
        console.print(
            f"[dim][Completed][/dim] {status_message.rstrip('.')} in {elapsed:.1f}s."
        )
    return response
