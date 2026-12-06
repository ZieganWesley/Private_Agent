"""Bounded transcript model shared by the chat screen and its tests."""

from __future__ import annotations

import threading
from collections import deque
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class TranscriptBlock:
    """One visible block in the conversation transcript."""

    role: str
    renderable: Any
    content: str = ""


class TranscriptModel:
    """Own the transcript, including the single in-progress assistant block.

    The renderer never invents a second history: it reads ``blocks`` and
    ``streaming`` from this object.  Keeping the bound here means resize, reset
    and scroll all operate on the same complete transcript.
    """

    def __init__(self, limit: int = 200) -> None:
        # Renderables are stored directly so callers can keep using the same
        # Rich objects they already render; TranscriptBlock remains the public
        # structured shape for callers that need role/content metadata.
        self.blocks: deque[Any] = deque(maxlen=max(1, int(limit)))
        self.streaming: TranscriptBlock | None = None
        self._limit = max(1, int(limit))
        self._lock = threading.RLock()

    def __len__(self) -> int:
        with self._lock:
            return len(self.blocks)

    def append(self, role: str, renderable: Any, *, content: str = "") -> None:
        with self._lock:
            self.blocks.append(renderable)

    def append_renderable(self, renderable: Any, *, role: str = "system") -> None:
        self.append(role, renderable)

    def replace_streaming(self, renderable: Any, *, content: str = "") -> None:
        with self._lock:
            self.streaming = TranscriptBlock(
                role="assistant", renderable=renderable, content=content
            )

    def clear_streaming(self) -> None:
        with self._lock:
            self.streaming = None

    def clear(self) -> None:
        with self._lock:
            self.blocks.clear()
            self.streaming = None

    def clear_with_banner(self, banner: Any = None) -> None:
        self.clear()
        if banner is not None:
            self.append_renderable(banner, role="banner")

    def visible_blocks(self, start: int = 0, end: int | None = None) -> list[Any]:
        with self._lock:
            items = list(self.blocks)
        if end is None:
            end = len(items)
        start = max(0, start)
        end = max(start, min(len(items), end))
        return items[start:end]


__all__ = ["TranscriptBlock", "TranscriptModel"]
