"""Model stand-in for debug runs: the operator types each model reply.

The debug model plugs into normal provider selection, so the real turn loop,
tools, permissions, memory and UI stay unchanged. Only the model is replaced:
instead of calling a provider it asks the operator for the reply.

Reply syntax (one input line, ``\\n`` becomes a newline):

* plain text: returned as the assistant message.
* ``TOOL: <name> {json object}``: returned as a tool call. Send several
  ``TOOL:`` lines to request several tool calls in one reply.
* ``?``: print the names of the bound tools.

Set ``PRIVATE_AGENT_DEBUG_MODEL_PROMPT`` to a file path to append every
prompt the model receives, one JSON object per call. This shows exactly what
context the model saw, including the resumed memory context.
"""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from typing import Any

from langchain_core.messages import AIMessage

DEBUG_MODEL_FLAG_ENV = "PRIVATE_AGENT_DEBUG_MODEL"
DEBUG_MODEL_PROMPT_ENV = "PRIVATE_AGENT_DEBUG_MODEL_PROMPT"
DEBUG_MODEL_NAME = "debug-model"
DEBUG_PROVIDER_NAME = "Debug (typed replies)"
_TOOL_PREFIX = "tool:"


def debug_model_enabled() -> bool:
    """Return whether this run uses the debug model."""
    return os.environ.get(DEBUG_MODEL_FLAG_ENV, "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def debug_capabilities() -> dict[str, Any]:
    """Report the capabilities a normal tool-capable local model reports."""
    return {
        "tools": True,
        "function_calls": True,
        "structured_output": False,
        "thinking": False,
        "vision": False,
        "audio": False,
        "context_window": None,
    }


def debug_local_runtime():
    """Build the local runtime entry shown in the provider menu."""
    from ..local_runtimes import LocalRuntime

    return LocalRuntime(
        name=DEBUG_PROVIDER_NAME,
        kind="debug",
        base_url="http://127.0.0.1:9/v1",
        models=(DEBUG_MODEL_NAME,),
    )


def parse_reply(raw: str) -> tuple[str, list[dict[str, Any]]]:
    """Turn one typed reply into assistant text and tool calls."""
    text_lines: list[str] = []
    tool_calls: list[dict[str, Any]] = []
    for line in str(raw).splitlines():
        stripped = line.strip()
        if not stripped.lower().startswith(_TOOL_PREFIX):
            text_lines.append(line)
            continue
        name, _, args_text = stripped[len(_TOOL_PREFIX) :].strip().partition(" ")
        name = name.strip()
        if not name:
            raise ValueError(
                "A TOOL line needs a tool name, "
                'for example: TOOL: read_local_file {"file_path": "README.md"}'
            )
        args_text = args_text.strip()
        args = json.loads(args_text) if args_text else {}
        if not isinstance(args, dict):
            raise ValueError(
                "TOOL arguments must be a JSON object, "
                'for example: {"file_path": "README.md"}'
            )
        tool_calls.append(
            {
                "name": name,
                "args": args,
                "id": f"debug-{uuid.uuid4().hex[:12]}",
                "type": "tool_call",
            }
        )
    text = "\n".join(text_lines).strip().replace("\\n", "\n")
    return text, tool_calls


def _message_text(message: Any) -> str:
    """Return a message's text, keeping non-string content readable."""
    content = getattr(message, "content", message)
    if isinstance(content, str):
        return content
    return json.dumps(content, ensure_ascii=False, default=str)


def _dump_prompt(messages: Any, call_index: int) -> None:
    """Append the prompt the model received when a dump path is configured."""
    path = os.environ.get(DEBUG_MODEL_PROMPT_ENV, "").strip()
    if not path:
        return
    try:
        rows = [
            {
                "role": str(getattr(message, "type", "") or ""),
                "content": _message_text(message),
            }
            for message in messages or []
        ]
        entry = {"call": call_index, "messages": rows}
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError, TypeError, ValueError:
        return


class DebugChatModel:
    """Chat-model shim that reads the assistant reply from the operator."""

    def __init__(self, *, input_fn=None):
        self.model_name = DEBUG_MODEL_NAME
        self.tools: list[Any] = []
        self.calls = 0
        self._input = input_fn

    def bind_tools(self, tools: Any):
        self.tools = list(tools or [])
        return self

    def _ask(self, prompt: str) -> str:
        if self._input is not None:
            return self._input(prompt)
        from ui.console import console

        return console.input(prompt)

    def _tool_names(self) -> str:
        names = [
            str(getattr(tool, "name", "") or getattr(tool, "func", ""))
            for tool in self.tools
        ]
        names = [name for name in names if name]
        return ", ".join(names) if names else "(no tools bound)"

    async def ainvoke(self, messages: Any) -> AIMessage:
        """Ask the operator for the reply the model would have produced."""
        self.calls += 1
        _dump_prompt(messages, self.calls)
        prompt = (
            "\\[debug model] Type the assistant reply "
            '(TOOL: name {json} for a tool call, "?" for tool names): '
        )
        while True:
            raw = await asyncio.to_thread(self._ask, prompt)
            if str(raw).strip() == "?":
                prompt = f"\\[debug model] Tools: {self._tool_names()}\nReply: "
                continue
            try:
                text, tool_calls = parse_reply(raw)
            except ValueError as exc:
                prompt = f"\\[debug model] {exc} Try again: "
                continue
            if text or tool_calls:
                return AIMessage(content=text, tool_calls=tool_calls)
            prompt = "\\[debug model] Empty reply ignored; type text or a TOOL line: "


__all__ = [
    "DEBUG_MODEL_FLAG_ENV",
    "DEBUG_MODEL_NAME",
    "DEBUG_MODEL_PROMPT_ENV",
    "DEBUG_PROVIDER_NAME",
    "DebugChatModel",
    "debug_capabilities",
    "debug_local_runtime",
    "debug_model_enabled",
    "parse_reply",
]
