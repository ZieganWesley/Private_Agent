"""Lightweight chat-style transcript rendering helpers.

These helpers avoid full-screen redraws: each message or streamed chunk is
written incrementally to the shared console.
"""

from __future__ import annotations

from typing import Any

from .console import console as _shared_console
from .markdown_view import print_markdown
from .states import empty_state


class ChatMessage:
    def __init__(self, role: str, content: str, timestamp: Any = None):
        self.role = role
        self.content = content
        self.timestamp = timestamp

    @property
    def avatar(self) -> str:
        return "You" if self.role.lower() in {"user", "you"} else "Agent"

    def render_text(self) -> str:
        return f"{self.avatar}: {self.content}"


class ChatTranscript:
    def __init__(self, console=None, sink=None):
        self.console = console or _shared_console
        self.sink = sink
        self.messages: list[ChatMessage] = []

    def add_message(
        self,
        role: str,
        content: str,
        timestamp: Any = None,
        markdown: bool = False,
        echo: bool = True,
    ) -> ChatMessage:
        message = ChatMessage(role, content, timestamp)
        self.messages.append(message)
        if not echo:
            return message
        if not (content or "").strip():
            self.console.print(empty_state("No message content."))
            return message
        if self.sink is not None:
            self.sink.add_transcript_message(role, content, markdown=markdown)
        elif markdown:
            self.console.print(f"[bold success]{message.avatar}:[/bold success]")
            print_markdown(self.console, content)
        else:
            self.console.print(message.render_text())
        return message

    def stream_chunk(
        self, role: str, chunk: str, end: str = "", markdown: bool = True
    ) -> None:
        # Assistant replies are Markdown; both this path and the live streaming
        # path render through ui.markdown_view so there is one parser.
        if self.sink is not None:
            self.sink.stream_transcript_chunk(role, chunk, markdown=markdown)
        elif markdown:
            print_markdown(self.console, chunk, end=end)
        else:
            self.console.print(chunk, end=end)


def render_chat_message(
    role: str,
    content: str,
    timestamp: Any = None,
    console=None,
    markdown: bool = False,
    echo: bool = True,
) -> str:
    message = ChatMessage(role, content, timestamp)
    target = console or _shared_console
    if not echo:
        return message.render_text()
    if markdown:
        target.print(f"[bold success]{message.avatar}:[/bold success]")
        print_markdown(target, content)
    else:
        target.print(message.render_text())
    return message.render_text()


# Backwards/alternate friendly aliases.
ChatUI = ChatTranscript
render_message = render_chat_message
stream_chunk = ChatTranscript.stream_chunk
