"""Model stand-in for debug runs: the operator types each model reply.

The debug model plugs into normal provider selection, so the real turn loop,
tools, permissions, memory and UI stay unchanged. Only the model is replaced:
instead of calling a provider it asks the operator for the reply.

Reply syntax (one input line, ``\\n`` becomes a newline):

* plain text: returned as the assistant message.
* ``TOOL: <name> {json object}``: returned as a tool call. Send several
  ``TOOL:`` lines to request several tool calls in one reply.
* ``?``: print the names of the bound tools.
"""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from typing import Any

from langchain_core.messages import AIMessage

DEBUG_MODEL_FLAG_ENV = "PRIVATE_AGENT_DEBUG_MODEL"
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
                'for example: TOOL: read_local_file {"path": "README.md"}'
            )
        args_text = args_text.strip()
        args = json.loads(args_text) if args_text else {}
        if not isinstance(args, dict):
            raise ValueError(
                "TOOL arguments must be a JSON object, "
                'for example: {"path": "README.md"}'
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


class DebugChatModel:
    """Chat-model shim that reads the assistant reply from the operator."""

    def __init__(self, *, input_fn=None, print_fn=None):
        self.model_name = DEBUG_MODEL_NAME
        self.tools: list[Any] = []
        self.calls = 0
        self._input = input_fn
        self._print = print_fn

    def bind_tools(self, tools: Any):
        self.tools = list(tools or [])
        return self

    def _ask(self, prompt: str) -> str:
        if self._input is not None:
            return self._input(prompt)
        from ui.console import console

        return console.input(prompt)

    def _show(self, markup: str) -> None:
        if self._print is not None:
            self._print(markup)
            return
        from ui.console import console

        console.print(markup)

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
        prompt = (
            "[debug model] Type the assistant reply "
            '(TOOL: name {json} for a tool call, "?" for tool names): '
        )
        while True:
            raw = await asyncio.to_thread(self._ask, prompt)
            if str(raw).strip() == "?":
                self._show(f"[info][debug model][/info] Tools: {self._tool_names()}")
                continue
            try:
                text, tool_calls = parse_reply(raw)
            except ValueError as exc:
                self._show(f"[warning][debug model] {exc}[/warning]")
                continue
            if text or tool_calls:
                return AIMessage(content=text, tool_calls=tool_calls)
            self._show(
                "[warning][debug model] Empty reply ignored; type text or a "
                "TOOL line.[/warning]"
            )


__all__ = [
    "DEBUG_MODEL_FLAG_ENV",
    "DEBUG_MODEL_NAME",
    "DEBUG_PROVIDER_NAME",
    "DebugChatModel",
    "debug_capabilities",
    "debug_local_runtime",
    "debug_model_enabled",
    "parse_reply",
]
