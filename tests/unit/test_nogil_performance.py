"""Unit tests for Python 3.14 free-threading (No-GIL), multi-core, and generator optimizations."""

from __future__ import annotations

import io
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from rich.console import Console
from rich.text import Text


def test_indexer_uses_thread_pool_when_gil_disabled(
    monkeypatch, tmp_path: Path
) -> None:
    """Under free-threading (_is_gil_enabled() == False), indexing must use threads."""
    from repository_intelligence.indexer import RepositoryIndex

    for i in range(10):
        (tmp_path / f"mod_{i}.py").write_text(
            f"def func_{i}(x):\n    return x + {i}\n",
            encoding="utf-8",
        )

    used_thread_pool = False
    orig_tpe = ThreadPoolExecutor

    class SpyThreadPoolExecutor(orig_tpe):
        def __init__(self, *args, **kwargs):
            nonlocal used_thread_pool
            used_thread_pool = True
            super().__init__(*args, **kwargs)

    import repository_intelligence.indexer as idx_mod

    monkeypatch.setattr(sys, "_is_gil_enabled", lambda: False, raising=False)
    monkeypatch.setattr(idx_mod.os, "cpu_count", lambda: 4)
    monkeypatch.setattr(idx_mod, "ThreadPoolExecutor", SpyThreadPoolExecutor)

    index = RepositoryIndex(tmp_path / "index.db")
    try:
        index.index_repository(tmp_path)
        assert used_thread_pool is True
        found = index.find_symbols("func_7")
        assert len(found) == 1
        assert found[0]["name"] == "func_7"
    finally:
        index.close()


def test_session_stats_concurrent_updates_are_race_free() -> None:
    """Concurrent record_tool_call and record_model_call must never lose increments."""
    from agent.session.session_stats import SessionStats

    stats = SessionStats()

    class FakeMsg:
        def __init__(self, content: str) -> None:
            self.content = content
            self.usage_metadata = {"input_tokens": 3, "output_tokens": 5}

    def worker() -> None:
        for _ in range(100):
            stats.record_tool_call("read_local_file")
            stats.record_model_call([FakeMsg("hi")], FakeMsg("ok"), 0.01, "m")

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert stats.tool_calls == 800
    assert stats.tools["read_local_file"] == 800
    assert stats.model_calls == 800
    assert stats.input_tokens == 2400
    assert stats.output_tokens == 4000


def test_iter_utf8_lines_streams_and_skips_binary(tmp_path: Path) -> None:
    """_iter_utf8_lines must stream text lines and abort cleanly on binary bytes."""
    import pytest

    from tools.filesystem import _iter_utf8_lines, _SearchLimitExceeded

    text_file = tmp_path / "sample.py"
    text_file.write_text("alpha\nbeta\ngamma\n", encoding="utf-8")
    assert list(_iter_utf8_lines(text_file, 1024)) == [
        (1, "alpha"),
        (2, "beta"),
        (3, "gamma"),
    ]

    bin_file = tmp_path / "binary.dat"
    bin_file.write_bytes(b"hello\x00world\n")
    assert list(_iter_utf8_lines(bin_file, 1024)) == []

    with pytest.raises(_SearchLimitExceeded):
        list(_iter_utf8_lines(text_file, 5))


def test_transcript_model_and_status_bar_thread_safety() -> None:
    """TranscriptModel and StatusBar must tolerate concurrent updates without races."""
    from ui.state import StatusState
    from ui.status_bar import (
        StatusBar,
        get_active_footer,
        register_active_footer,
        unregister_active_footer,
    )
    from ui.transcript_model import TranscriptModel

    model = TranscriptModel(limit=500)
    con = Console(file=io.StringIO(), width=80, height=24, no_color=True)
    bar = StatusBar(con, lambda: StatusState(model="m"), enabled=True)
    register_active_footer(con, bar)
    assert get_active_footer(con) is bar

    def writer(tid: int) -> None:
        for i in range(50):
            model.append("assistant", Text(f"t{tid}-{i}"))
            bar.set_busy(f"step {i}", "processing")
            bar._render()

    threads = [threading.Thread(target=writer, args=(t,)) for t in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(model) == 200
    unregister_active_footer(con)
    assert get_active_footer(con) is None
