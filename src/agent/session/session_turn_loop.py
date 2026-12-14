"""The agent tool loop for one turn of an interactive session.

Extracted from ``src/agent/session/session_run_turns.py``. The loop keeps the
same behaviour: it runs tool calls, applies the round and call limits, feeds
steering prompts back to the model, and asks for a final answer when the
budget ends.
"""

from __future__ import annotations

import functools
from typing import Any

from ui.markup import plan_line


def compaction_notice(text: str, *, session_ui: Any) -> None:
    """Report one context-compaction step through the session UI."""
    session_ui.print(f"[info][Context][/info] {text}")


async def run_agent_turn(
    response: Any,
    *,
    session_ui: Any,
    f_state: Any,
    turn_control: Any,
    steering_channel: Any,
    messages: list[Any],
    tool_iteration_limit: int | None,
    tool_call_limit: int | None,
    turn_limits: Any,
    planning_only: bool,
    turn_permission_mode: str,
    provider_type: str,
    capabilities: dict[str, Any],
    start_time: float,
    deadline: float,
    memory: Any,
    network_consent_state: Any,
    planning_research_citations: list[str],
    session_id: str,
    base_tools_list: list[Any],
    user_input: str,
    llm: Any,
    llm_with_tools: Any,
    tools_list: list[Any],
    context_stats: dict[str, Any],
    selected_model: str,
    thinking_enabled: bool,
) -> tuple[Any, list[Any], Any]:
    """Run the plan/act/verify loop until the model answers without tools."""
    from .. import agent_metrics as _metrics
    from .. import runtime as _rt

    iteration = 0
    tool_call_count = 0
    while getattr(response, "tool_calls", None) and (
        tool_iteration_limit is None or iteration < tool_iteration_limit
    ):
        iteration += 1
        _iter_start = _rt.f_integration.record_iteration(f_state, iteration)
        if (
            iteration == 1
            and response.content
            and not isinstance(response, _rt.AIMessageChunk)
        ):
            plan_text = str(response.content).strip()
            if plan_text:
                session_ui.print_markup(plan_line(plan_text))
        iteration_label = (
            f"{iteration} of {tool_iteration_limit}"
            if tool_iteration_limit is not None
            else str(iteration)
        )
        session_ui.print_markup(
            f"[info][Agent Loop] Plan/act/verify step {iteration_label}...[/info]"
        )
        for tool_call in response.tool_calls:
            _rt._display_tool_request(tool_call)
        messages.append(response)
        tool_tasks = []
        blocked_tool_messages = []
        declined_media_calls = []
        authorized_planning_searches = {}
        state = _rt._PreflightState(
            tool_tasks=[],
            blocked_tool_messages=[],
            declined_media_calls=[],
            planning_tool_seen=False,
            authorized_planning_searches={},
            task_action_seen=False,
            tool_call_count=tool_call_count,
        )
        # Permission, consent, and approval prompts read stdin;
        # the steering reader must not compete with them.
        if steering_channel:
            steering_channel.pause()
        await _rt._preflight_tool_calls(
            response=response,
            state=state,
            network_consent_state=network_consent_state,
            provider_type=provider_type,
            capabilities=capabilities,
            planning_only=planning_only,
            turn_permission_mode=turn_permission_mode,
            tool_call_limit=tool_call_limit,
            start_time=start_time,
            deadline=deadline,
            memory=memory,
            planning_research_citations=planning_research_citations,
            console=_rt.console,
        )
        tool_tasks = state.tool_tasks
        blocked_tool_messages = state.blocked_tool_messages
        declined_media_calls = state.declined_media_calls
        authorized_planning_searches = state.authorized_planning_searches
        tool_call_count = state.tool_call_count
        _executed_tool_names = [
            str(call.get("name") or "unknown")
            for call in (getattr(response, "tool_calls", None) or [])
        ]
        response, stop = await _rt._execute_tool_batch(
            response=response,
            session_id=session_id,
            tool_tasks=tool_tasks,
            blocked_tool_messages=blocked_tool_messages,
            declined_media_calls=declined_media_calls,
            authorized_planning_searches=authorized_planning_searches,
            planning_research_citations=planning_research_citations,
            messages=messages,
            provider_type=provider_type,
            planning_only=planning_only,
            deadline=deadline,
            console=_rt.console,
            memory=memory,
        )
        if steering_channel:
            steering_channel.resume()
        for _tool_name in _executed_tool_names:
            _metrics.record("tool", _tool_name)
        _rt.f_integration.finish_iteration(f_state, iteration, _iter_start, "ok")
        _metrics.record(
            "round",
            "completed",
            round(_rt.time.monotonic() - _iter_start, 3),
            {"step": iteration},
        )
        if getattr(state, "capability_approved", False):
            tools_list, llm_with_tools = _rt.f_integration.rebuild_tools(
                base_tools_list,
                user_input,
                llm,
            )
        if stop or turn_control.stop_requested:
            break
        for steer in turn_control.drain():
            messages.append(_rt.HumanMessage(content=steer.prompt_text))
        await _rt.compact_loop_messages(
            llm,
            messages,
            context_stats["max"],
            threshold=_rt.CONTEXT_COMPACTION_THRESHOLD,
            max_chars=_rt.CONTEXT_SUMMARY_CHARS,
            notify=functools.partial(compaction_notice, session_ui=session_ui),
            model_name=selected_model,
        )
        usage = (_rt.messages_tokens(messages), context_stats["max"])
        _plan_summary = _rt.f_integration.get_plan_summary(f_state)
        # Only inject real (non-synthetic) plans into the model context.
        if _plan_summary and not _rt.f_integration.is_synthetic_plan(f_state):
            messages.append(_rt.SystemMessage(content=f"[Task plan]\n{_plan_summary}"))
        try:
            response = await _rt._invoke_with_status(
                llm_with_tools,
                messages,
                deadline,
                model_name=selected_model,
                status_message="Processing tool outputs...",
                local_model=provider_type == "local",
                first_local_turn=False,
                thinking_enabled=thinking_enabled,
                context_usage=usage,
                cancel_event=turn_control.cancel_event,
            )
        except Exception as exc:  # noqa: BLE001 - wraps any model error after tool execution; re-raised as RuntimeError
            if provider_type == "online":
                raise RuntimeError(
                    "Online model failed after tool execution. "
                    + _rt._online_request_failure(exc)
                ) from None
            raise RuntimeError(f"Model failed after tool execution: {exc}") from exc
    if getattr(response, "tool_calls", None):
        messages.append(response)
        limit_message = turn_limits.stop_message()
        messages.extend(
            _rt.ToolMessage(
                content=limit_message,
                tool_call_id=call.get("id"),
            )
            for call in response.tool_calls
        )
        if deadline <= _rt.time.monotonic():
            response = _rt.AIMessage(
                content="The task execution budget was exhausted. "
                "Some work may be complete, but the requested outcome "
                "was not verified."
            )
        else:
            response = await _rt._invoke_with_status(
                llm,
                messages
                + [
                    _rt.SystemMessage(
                        content="Stop requesting tools. Report what was completed, "
                        "what remains unverified, and that the execution budget ended."
                    )
                ],
                deadline,
                model_name=selected_model,
                status_message="Finalizing response...",
                local_model=provider_type == "local",
                first_local_turn=False,
                thinking_enabled=thinking_enabled,
                cancel_event=turn_control.cancel_event,
            )
    if (
        not getattr(response, "tool_calls", None)
        and not _rt.message_text(response).strip()
        and any(isinstance(m, _rt.ToolMessage) for m in messages)
        and deadline > _rt.time.monotonic()
    ):
        session_ui.print_markup(
            "[info][Context][/info] The model gave no answer after the tool "
            "results; asking it once to answer from them..."
        )
        response = await _rt._invoke_with_status(
            llm,
            messages
            + [
                _rt.SystemMessage(
                    content="Answer the user's request now in plain text, "
                    "using the tool results above."
                )
            ],
            deadline,
            model_name=selected_model,
            status_message="Finalizing response...",
            local_model=provider_type == "local",
            first_local_turn=False,
            thinking_enabled=thinking_enabled,
            cancel_event=turn_control.cancel_event,
        )
    return response, tools_list, llm_with_tools
