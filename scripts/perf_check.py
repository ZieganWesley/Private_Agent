"""Measure startup, RAG chunking and indexing, chat rendering, tool evaluation,
sandbox validation, completion and token counting.


Wall-clock seconds differ between machines, so the check does not compare
seconds. Each measurement is reported relative to a calibration workload run
by the same interpreter on the same machine: a fixed pure-Python task for the
RAG refresh, scroll render and completion, and the same task in a fresh child
process (which also pays interpreter startup) for the startup import. The
in-process benchmarks are measured in interleaved pairs: every pair times
the calibration workload and then an equally sized chunk of benchmark work,
and the sums of both are compared. A slow phase of the machine scales both
sums instead of landing on one independently measured sample, so the ratios
are stable and hardware independent. The check fails when any ratio grows by
more than 20% against ``scripts/perf_baseline.json``.

A failure up to twice the limit is re-measured once and combined by median,
so one noisy host phase does not fail the gate. The RAG and calibration
corpora share one temporary folder on the same filesystem. The RAG
chunking/indexing benchmark (reported under the baseline key ``rag_refresh``)
reads its corpus once during setup and times chunking and indexing only; it
does not gate file reads. The corpus read time stays visible in
``reference_seconds`` as ``rag_corpus_read`` so a slow container filesystem
is reported, never gated. ``tests/unit/test_rag_refresh_reads.py`` runs the
real indexer on a fixed corpus and checks that each new or changed file gets
exactly one content read.

The baseline stores the ratios it compares plus one ``reference_seconds``
block that is informational only, measured on the machine named in
``reference_hardware``; nothing compares against it.

Usage:
    python scripts/perf_check.py            # compare with the baseline
    python scripts/perf_check.py --check    # same as the default comparison
    python scripts/perf_check.py --update-baseline
"""

from __future__ import annotations

import argparse
import datetime
import gc
import json
import os
import pathlib
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[1]
BASELINE_PATH = pathlib.Path(__file__).with_name("perf_baseline.json")
GROWTH_LIMIT = 0.20
# A failure up to twice the limit is re-measured once, so one noisy host phase
# does not fail the gate while a real regression still reports the same growth.
RETRY_MARGIN = GROWTH_LIMIT * 2
# Bumped when the measurement methodology changes, so ratios recorded by an
# older method are rejected instead of being read as a regression.
BASELINE_FORMAT = 6
CORPUS_FILES = 300
CORPUS_SECTIONS = 8
# Interleaved pairs per in-process benchmark: each pair times the calibration
# workload and then an equally sized chunk of work, and the totals are summed.
# A slow phase of the machine scales both totals and cancels in the ratio.
RATIO_PAIRS = 5
RAG_REFRESHES_PER_PAIR = 12
SCROLL_FRAMES_PER_PAIR = 100
KEYS_PER_PAIR = 100
REPAINT_FRAMES_PER_PAIR = 100
COMPLETION_LINES_PER_PAIR = 180
TOOL_CALCULATIONS_PER_PAIR = 300
SANDBOX_PATHS_PER_PAIR = 4_000
# Child-process startup is timed once per pair instead of interleaving, so a
# few pairs are combined with a median to absorb one-off startup costs.
STARTUP_PAIRS = 3
# --update-baseline measures this often and records the median, so one slow
# phase of the machine cannot widen the 20% limit for every later check.
BASELINE_UPDATE_RUNS = 3
# Repeated measurements are combined with a median so one noisy run cannot
# fail (or widen) the gate on its own.
COLLECT_RUNS = 3
# The benchmarks below are compared against the baseline, in this order.
COMPARED_RATIOS = (
    "startup_import",
    "rag_refresh",
    "scroll_render",
    "completion",
    "tool_calculation",
    "sandbox_validation",
    "keystroke_latency",
    "populated_repaint",
)
# Sized to take roughly a quarter second, so it is large compared with timer
# and interpreter noise but small compared with the startup import it scales.
CALIBRATION_ITERATIONS = 2_400_000
CALIBRATION_PARTS = 360_000

_STARTUP_CODE = "import agent.runtime"

_STARTUP_CALIBRATION_CODE = """
import json
import sys
import time

sys.path.insert(0, {scripts_directory!r})
sys.path.insert(0, {src_directory!r})

started = time.perf_counter()
import agent.runtime  # noqa: E402
import_seconds = time.perf_counter() - started

from perf_check import _calibration_workload  # noqa: E402

started = time.perf_counter()
_calibration_workload()
calibration_seconds = time.perf_counter() - started

print(json.dumps({{"import": import_seconds, "calibration": calibration_seconds}}))
"""

_CALIBRATION_CODE = """
import sys

sys.path.insert(0, {scripts_directory!r})
from perf_check import _calibration_workload

print(_calibration_workload())
"""

_OFFLINE_TOKEN_CODE = """
import socket

def _blocked(*args, **kwargs):
    raise OSError("network disabled for the performance check")

class _BlockedSocket(socket.socket):
    def connect(self, *args, **kwargs):
        _blocked()

socket.socket = _BlockedSocket
socket.create_connection = _blocked
from agent.prompts import token_count

print(token_count("offline token counting " * 200))
"""


_CALIBRATION_CORPUS: list[pathlib.Path] | None = None
_CALIBRATION_CORPUS_DIR: tempfile.TemporaryDirectory[str] | None = None
_CALIBRATION_CORPUS_ROOT: pathlib.Path | None = None


def _reset_calibration_corpus() -> None:
    """Drop the cached calibration files and remove a private temp folder."""
    global _CALIBRATION_CORPUS, _CALIBRATION_CORPUS_DIR, _CALIBRATION_CORPUS_ROOT
    _CALIBRATION_CORPUS = None
    _CALIBRATION_CORPUS_ROOT = None
    if _CALIBRATION_CORPUS_DIR is not None:
        _CALIBRATION_CORPUS_DIR.cleanup()
        _CALIBRATION_CORPUS_DIR = None


def _ensure_calibration_corpus() -> list[pathlib.Path]:
    """Create a small on-disk corpus so calibration stresses file I/O and
    hashing like the RAG refresh benchmark does."""
    global _CALIBRATION_CORPUS, _CALIBRATION_CORPUS_DIR
    if _CALIBRATION_CORPUS is not None:
        return _CALIBRATION_CORPUS
    if _CALIBRATION_CORPUS_ROOT is not None:
        directory = _CALIBRATION_CORPUS_ROOT
    else:
        if _CALIBRATION_CORPUS_DIR is None:
            _CALIBRATION_CORPUS_DIR = tempfile.TemporaryDirectory(
                prefix="perf-cal-corpus-"
            )
        directory = pathlib.Path(_CALIBRATION_CORPUS_DIR.name)
    directory.mkdir(parents=True, exist_ok=True)
    files: list[pathlib.Path] = []
    for index in range(64):
        path = directory / f"cal-{index:03d}.md"
        path.write_text(
            f"# Document {index}\n\n"
            + ("Paragraph about indexing and retrieval. " * 40 + "\n\n") * 6,
            encoding="utf-8",
        )
        files.append(path)
    _CALIBRATION_CORPUS = files
    return files


def _calibration_workload() -> int:
    """Fixed CPU-bound work mixing arithmetic, string processing, tokenization,
    and hashing so the calibration stresses the same kinds of operations as
    the benchmark workloads (rag refresh, completion, scroll render, ...).

    A pure-arithmetic calibration does not scale the same way as string/BM25
    work across machines, which made the interleaved ratios machine-profile
    dependent. Mixing in tokenization, counting and string building keeps the
    calibration on the same code paths so machine speed cancels in the ratio.
    """
    import hashlib
    import re

    total = 0
    for index in range(CALIBRATION_ITERATIONS):
        total += (index * index) % 977
    # Tokenization + counting, representative of rag refresh / completion.
    text = " ".join(f"token-{index % 97}" for index in range(CALIBRATION_PARTS))
    tokens = re.findall(r"\w+", text)
    counts: dict[str, int] = {}
    for token in tokens:
        counts[token] = counts.get(token, 0) + 1
    parts = [f"token-{index % 97}" for index in range(CALIBRATION_PARTS)]
    joined = " ".join(parts)
    total += len(joined.split())
    total += sum(counts.values())
    total += len(counts)
    # File I/O + hashing, representative of the RAG refresh workload.
    for path in _ensure_calibration_corpus():
        content = path.read_text(encoding="utf-8")
        total += len(content.split())
        total += int(hashlib.sha256(content.encode("utf-8")).hexdigest(), 16) % 1000
    return total


def _child_environment(home: pathlib.Path) -> dict[str, str]:
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        [str(ROOT / "src"), str(pathlib.Path(__file__).parent)]
    )
    environment["HOME"] = str(home)
    environment["XDG_CONFIG_HOME"] = str(home / ".config")
    environment.pop("PYTHONHASHSEED", None)
    return environment


def measure_startup_import(runs: int = 3) -> float:
    """Return the median seconds spent importing the runtime in a child."""
    timings = []
    with tempfile.TemporaryDirectory() as home:
        environment = _child_environment(pathlib.Path(home))
        for _ in range(runs):
            started = time.perf_counter()
            subprocess.run(
                [sys.executable, "-c", _STARTUP_CODE],
                check=True,
                capture_output=True,
                env=environment,
                timeout=180,
            )
            timings.append(time.perf_counter() - started)
    return statistics.median(timings)


def measure_process_calibration(runs: int = 3) -> float:
    """Return the median seconds for interpreter start plus calibration work."""
    timings = []
    expected = _calibration_workload()
    code = _CALIBRATION_CODE.format(
        scripts_directory=str(pathlib.Path(__file__).parent)
    )
    with tempfile.TemporaryDirectory() as home:
        environment = _child_environment(pathlib.Path(home))
        for _ in range(runs):
            started = time.perf_counter()
            completed = subprocess.run(
                [sys.executable, "-c", code],
                check=True,
                capture_output=True,
                env=environment,
                text=True,
                timeout=180,
            )
            timings.append(time.perf_counter() - started)
            if completed.stdout.strip() != str(expected):
                raise RuntimeError(
                    "The calibration workload returned an unexpected result: "
                    f"{completed.stdout.strip()!r}"
                )
    return statistics.median(timings)


def measure_inprocess_calibration(runs: int = 3) -> float:
    """Return the median seconds for the calibration work in this process."""
    timings = []
    for _ in range(runs):
        started = time.perf_counter()
        _calibration_workload()
        timings.append(time.perf_counter() - started)
    return statistics.median(timings)


def _fixed_corpus(root: pathlib.Path) -> list[pathlib.Path]:
    files = []
    for index in range(CORPUS_FILES):
        body = "\n\n".join(
            f"## Section {section}\n\n"
            f"Paragraph {section} of document {index} explains the fixed "
            "corpus used by the performance check in plain prose so chunking "
            "work is stable between runs and machines. " * 3
            for section in range(CORPUS_SECTIONS)
        )
        path = root / f"doc-{index:03d}.md"
        path.write_text(f"# Document {index}\n\n{body}\n", encoding="utf-8")
        files.append(path)
    return files


def _rag_refresh(files: list[pathlib.Path], contents: dict[pathlib.Path, str]) -> None:
    """Chunk and index the fixed corpus once with a cold chunk cache.

    This benchmark gates chunking and indexing only. Contents are read once
    during setup so host filesystem speed cannot dominate the gate; the read
    time is reported separately. A deterministic unit guard covers the real
    indexer's content-read count.
    """
    from langchain_core.documents import Document

    from rag import indexing
    from rag.retrieval import HybridRAGRetriever

    indexing.clear_chunk_cache()
    documents = []
    for path in files:
        content = contents[path]
        for chunk in indexing._split_into_chunks(content, extension=".md"):
            documents.append(
                Document(
                    page_content=chunk,
                    metadata={"source": str(path), "chunk": len(documents)},
                )
            )
    HybridRAGRetriever(None, documents)


def _rag_refresh_batch(
    files: list[pathlib.Path],
    contents: dict[pathlib.Path, str],
    refreshes: int,
) -> None:
    for _ in range(refreshes):
        _rag_refresh(files, contents)


def measure_offline_token_count(runs: int = 2) -> tuple[float, int]:
    """Count tokens in a child whose network access raises, then time it."""
    timings = []
    counted = 0
    with tempfile.TemporaryDirectory() as home:
        environment = _child_environment(pathlib.Path(home))
        for _ in range(runs):
            started = time.perf_counter()
            completed = subprocess.run(
                [sys.executable, "-c", _OFFLINE_TOKEN_CODE],
                check=True,
                capture_output=True,
                env=environment,
                text=True,
                timeout=120,
            )
            timings.append(time.perf_counter() - started)
            counted = int(completed.stdout.strip().splitlines()[-1])
    return statistics.median(timings), counted


def ratio(value: float, calibration: float) -> float:
    """Express a measurement in calibration units, guarding a zero divisor."""
    if calibration <= 0:
        raise ValueError("calibration measurement must be positive")
    return value / calibration


def _over_limit(
    current: dict[str, float],
    baseline: dict[str, float],
    *,
    limit: float = GROWTH_LIMIT,
) -> list[str]:
    """Return compared benchmark keys that exceed ``limit`` over the baseline."""
    keys = []
    for key in COMPARED_RATIOS:
        previous = baseline.get(key)
        now = current.get(key)
        if not previous or now is None:
            continue
        if now > previous * (1 + limit):
            keys.append(key)
    return keys


def _within_retry_margin(current: dict[str, float], baseline: dict[str, float]) -> bool:
    """Return whether every failure is small enough to justify one re-measure."""
    return not _over_limit(current, baseline, limit=RETRY_MARGIN)


def compare(current: dict[str, float], baseline: dict[str, float]) -> list[str]:
    """Return human-readable regressions over ``GROWTH_LIMIT`` in ratio units."""
    problems = []
    for key in _over_limit(current, baseline):
        previous = baseline[key]
        now = current[key]
        problems.append(
            f"{key} grew from {previous:.2f}x to {now:.2f}x its calibration "
            f"workload (limit {GROWTH_LIMIT:.0%})"
        )
    return problems


def _scroll_screen() -> tuple[Any, Any, Any]:
    """Build a populated chat screen and the options a live frame renders with."""
    from rich.console import Console
    from rich.text import Text

    from ui.chat_screen import ChatScreenUI

    console = Console(width=120, height=40)
    screen = ChatScreenUI(console)
    for index in range(200):
        screen.append(Text(f"block {index} " + ("x " * 20)))
    options = console.options.update(width=120, height=40)
    return console, screen, options


def _scroll_and_paint(console, screen, options, frames: int) -> None:
    """Scroll one block per frame and force the render the live display does."""
    for _ in range(frames):
        if screen.scroll_offset >= len(screen.history) - 1:
            screen.scroll_to_bottom()
        screen.scroll_by(1)
        # Force the same frame render the live display performs on every tick;
        # building the renderable alone would only measure layout.
        list(console.render(screen.render(), options))


def _input_screen() -> tuple[Any, Any]:
    """Build a started chat screen over a populated transcript."""
    from rich.console import Console
    from rich.text import Text

    from ui.chat_screen import ChatScreenUI

    console = Console(width=120, height=40)
    screen = ChatScreenUI(console)
    for index in range(200):
        screen.append(Text(f"block {index} " + ("x " * 20)))
    screen.start()
    return console, screen


def _keystroke_workload(screen: Any, keys: int) -> None:
    """Type keys into the live buffer and repaint after each one."""
    for _ in range(keys):
        screen.input_buffer += "x"
        screen.refresh()
    screen.input_buffer = ""


def _repaint_workload(screen: Any, frames: int) -> None:
    """Repaint a populated screen without scrolling."""
    for _ in range(frames):
        screen.refresh()


def _completion_completer():
    """Build the slash-command completer over a large command catalogue."""
    from pathlib import Path

    from ui.completion import CommandCompleter

    commands = {f"/th-{index:04d}": "description" for index in range(1000)}
    commands.update(
        {
            "/thinking": "Toggle thinking.",
            "/through": "Search through.",
            "/theta": "Theta command.",
        }
    )
    return CommandCompleter(
        Path.cwd(),
        commands=commands,
        disabled_commands=frozenset(("/thinking", "/effort")),
    )


def _completion_batch(completer, lines: int) -> None:
    for _ in range(lines):
        completer.suggestions("/th")


def _calculator_workload(units: int) -> None:
    """Evaluate real calculator expressions through the tool's AST evaluator."""
    from tools.calculator import calculate

    for index in range(units):
        calculate.invoke(
            {"expression": f"sqrt({index + 1}) + {index} * 2 - {index % 7}"}
        )


def _sandbox_validation_workload(units: int) -> None:
    """Validate real workspace paths, allowing and denying, in the sandbox."""
    from sandbox import SandboxManager

    for index in range(units):
        if index % 4 == 3:
            try:
                SandboxManager.validate_path(f"/etc/perf-check-{index}.txt")
            except PermissionError:
                continue
        else:
            SandboxManager.validate_path(f"nested/file-{index}.txt")


def interleaved_ratio(
    workload, calibration, units_per_pair: int, *, pairs: int = RATIO_PAIRS
) -> tuple[float, float]:
    """Return ``(ratio, per-unit seconds)`` from interleaved work and calibration.

    Every pair times the calibration workload and then a chunk of benchmark
    work sized to take about as long, and the totals are summed.  A slow phase
    of the machine therefore scales both totals and cancels in the ratio,
    instead of landing on one independently measured sample.
    """
    workload_total = 0.0
    calibration_total = 0.0
    units = 0
    pairs = max(1, pairs)
    for _ in range(pairs):
        started = time.perf_counter()
        calibration()
        calibration_total += time.perf_counter() - started
        started = time.perf_counter()
        workload(units_per_pair)
        workload_total += time.perf_counter() - started
        units += units_per_pair
    per_unit = workload_total / units
    return ratio(per_unit, calibration_total / pairs), per_unit


def _calibration_sample() -> float:
    """Time a single calibration workload: the unit every ratio is in."""
    return measure_inprocess_calibration(runs=1)


def measure_startup_ratio(pairs: int = STARTUP_PAIRS) -> tuple[float, float, float]:
    """Return ``(ratio, import seconds, calibration seconds)`` per child pair.

    Both timings are taken inside a single child process, so interpreter
    startup is excluded from the ratio instead of being measured twice in
    separate processes.
    """
    ratios = []
    imports = []
    calibrations = []
    code = _STARTUP_CALIBRATION_CODE.format(
        scripts_directory=str(pathlib.Path(__file__).parent),
        src_directory=str(ROOT / "src"),
    )
    for _ in range(max(1, pairs)):
        with tempfile.TemporaryDirectory() as home:
            environment = _child_environment(pathlib.Path(home))
            completed = subprocess.run(
                [sys.executable, "-c", code],
                check=True,
                capture_output=True,
                env=environment,
                text=True,
                timeout=180,
            )
        payload = json.loads(completed.stdout.strip().splitlines()[-1])
        import_seconds = float(payload["import"])
        calibration_seconds = float(payload["calibration"])
        ratios.append(ratio(import_seconds, calibration_seconds))
        imports.append(import_seconds)
        calibrations.append(calibration_seconds)
    return (
        statistics.median(ratios),
        statistics.median(imports),
        statistics.median(calibrations),
    )


def bench_adaptive_power_and_ribbon() -> dict[str, float]:
    """Measure AdaptivePowerManager and responsive 1/2-line ribbon rendering."""
    import time as _t
    from io import StringIO

    from rich.console import Console

    from ui.chat_screen import ChatScreenUI
    from ui.power_profile import AdaptivePowerManager

    pm = AdaptivePowerManager()
    t0 = _t.perf_counter()
    for _ in range(1000):
        pm.current_profile()
    power_ms = (_t.perf_counter() - t0) * 1000.0

    screen = ChatScreenUI(Console(file=StringIO(), width=160, height=30, no_color=True))
    t1 = _t.perf_counter()
    for w in (220, 120, 60):
        for _ in range(50):
            screen._ribbon_lines(w)
    ribbon_ms = (_t.perf_counter() - t1) * 1000.0
    return {"power_profile_1000_ms": power_ms, "ribbon_responsive_150_ms": ribbon_ms}


def collect_results(work_root: pathlib.Path | None = None) -> dict:
    """Measure everything once and return seconds, ratios and calibration.

    The RAG corpus and the calibration corpus share one temporary folder on
    the same filesystem, so filesystem speed and load affect both sides of
    the ratio and cancel instead of adding noise to the gate.
    """
    if work_root is None:
        with tempfile.TemporaryDirectory(prefix="perf-check-") as directory:
            return collect_results(pathlib.Path(directory))
    global _CALIBRATION_CORPUS_ROOT
    _reset_calibration_corpus()
    _CALIBRATION_CORPUS_ROOT = work_root / "calibration"
    try:
        return _collect_results(work_root)
    finally:
        _reset_calibration_corpus()


def _collect_results(work_root: pathlib.Path) -> dict:
    """Measure everything once inside the shared temporary folder."""
    gc.disable()
    # The RAG corpus and calibration corpus live under one temp folder; the
    # helper uses ``_CALIBRATION_CORPUS_ROOT`` set by the wrapper.
    startup_ratio, startup_seconds, process_calibration = measure_startup_ratio()
    completer = _completion_completer()
    _completion_batch(completer, 1)  # warm the command lookups before timing
    completion_ratio, completion_seconds = interleaved_ratio(
        lambda lines: _completion_batch(completer, lines),
        _calibration_sample,
        COMPLETION_LINES_PER_PAIR,
    )
    console, screen, options = _scroll_screen()
    _scroll_and_paint(console, screen, options, 1)  # warm the frame caches
    scroll_ratio, scroll_seconds = interleaved_ratio(
        lambda frames: _scroll_and_paint(console, screen, options, frames),
        _calibration_sample,
        SCROLL_FRAMES_PER_PAIR,
    )
    key_console, key_screen = _input_screen()
    _keystroke_workload(key_screen, 1)  # warm the input path
    keystroke_ratio, keystroke_seconds = interleaved_ratio(
        lambda keys: _keystroke_workload(key_screen, keys),
        _calibration_sample,
        KEYS_PER_PAIR,
    )
    repaint_console, repaint_screen = _input_screen()
    _repaint_workload(repaint_screen, 1)  # warm the repaint path
    repaint_ratio, repaint_seconds = interleaved_ratio(
        lambda frames: _repaint_workload(repaint_screen, frames),
        _calibration_sample,
        REPAINT_FRAMES_PER_PAIR,
    )
    _calculator_workload(1)  # warm the tool imports and argument validation
    tool_ratio, tool_seconds = interleaved_ratio(
        _calculator_workload,
        _calibration_sample,
        TOOL_CALCULATIONS_PER_PAIR,
    )
    with tempfile.TemporaryDirectory() as sandbox_root:
        from sandbox import SandboxManager

        SandboxManager.set_root(sandbox_root)
        _sandbox_validation_workload(1)  # warm the sandbox root checks
        sandbox_ratio, sandbox_seconds = interleaved_ratio(
            _sandbox_validation_workload,
            _calibration_sample,
            SANDBOX_PATHS_PER_PAIR,
        )
    with tempfile.TemporaryDirectory(
        dir=work_root, prefix="rag-corpus-"
    ) as corpus_root:
        files = _fixed_corpus(pathlib.Path(corpus_root))
        # Read the corpus once outside the timed loop. Per-file read latency
        # varies by orders of magnitude on container filesystems and used to
        # dominate this ratio with no RAG code change. The read time is kept
        # in reference_seconds as rag_corpus_read and never gates.
        read_started = time.perf_counter()
        contents = {path: path.read_text(encoding="utf-8") for path in files}
        corpus_read_seconds = time.perf_counter() - read_started
        _rag_refresh(files, contents)  # warm imports, tokenizer and chunk caches
        refresh_ratio, refresh_seconds = interleaved_ratio(
            lambda refreshes: _rag_refresh_batch(files, contents, refreshes),
            _calibration_sample,
            RAG_REFRESHES_PER_PAIR,
        )
    cpu_calibration = measure_inprocess_calibration()
    token_seconds, counted_tokens = measure_offline_token_count()
    adaptive = bench_adaptive_power_and_ribbon()
    gc.enable()
    return {
        "ratios": {
            "startup_import": round(startup_ratio, 4),
            "rag_refresh": round(refresh_ratio, 4),
            "scroll_render": round(scroll_ratio, 4),
            "completion": round(completion_ratio, 4),
            "tool_calculation": round(tool_ratio, 4),
            "sandbox_validation": round(sandbox_ratio, 4),
            "keystroke_latency": round(keystroke_ratio, 4),
            "populated_repaint": round(repaint_ratio, 4),
        },
        "calibration_seconds": {
            "child_process": round(process_calibration, 4),
            "in_process": round(cpu_calibration, 4),
        },
        "reference_seconds": {
            "startup_import": round(startup_seconds, 3),
            "rag_refresh": round(refresh_seconds, 3),
            "rag_corpus_read": round(corpus_read_seconds, 3),
            "scroll_render": round(scroll_seconds, 3),
            "completion": round(completion_seconds, 3),
            "tool_calculation": round(tool_seconds, 3),
            "sandbox_validation": round(sandbox_seconds, 3),
            "keystroke_latency": round(keystroke_seconds, 3),
            "populated_repaint": round(repaint_seconds, 3),
            "offline_token_count": round(token_seconds, 3),
            "power_profile_1000_ms": round(adaptive["power_profile_1000_ms"], 3),
            "ribbon_responsive_150_ms": round(adaptive["ribbon_responsive_150_ms"], 3),
        },
        "offline_token_count": counted_tokens,
    }


def _median_results(samples: list[dict]) -> dict:
    """Combine repeated measurements with a per-benchmark median."""
    return {
        "ratios": {
            key: round(
                statistics.median(sample["ratios"][key] for sample in samples), 4
            )
            for key in COMPARED_RATIOS
        },
        "calibration_seconds": {
            key: round(
                statistics.median(
                    sample["calibration_seconds"][key] for sample in samples
                ),
                4,
            )
            for key in samples[0]["calibration_seconds"]
        },
        "reference_seconds": {
            key: round(
                statistics.median(
                    sample["reference_seconds"][key] for sample in samples
                ),
                3,
            )
            for key in samples[0]["reference_seconds"]
        },
        "offline_token_count": samples[0]["offline_token_count"],
    }


def _write_baseline(results: dict) -> None:
    baseline = {
        "format": BASELINE_FORMAT,
        "description": (
            "Ratios measured on the machine below, relative to a fixed "
            "pure-Python calibration workload. Each in-process ratio comes "
            "from interleaved pairs: the calibration workload and an equally "
            "sized chunk of benchmark work are timed alternately and both "
            "totals are summed, and the recorded value is the median of "
            "repeated measurements. Only 'ratios' is compared; "
            "'reference_seconds' is a one-off wall-clock measurement kept for "
            "context and is never used by the check."
        ),
        "reference_measured_at": datetime.date.today().isoformat(),
        "reference_hardware": {
            "platform": platform.platform(),
            "python": sys.version.split()[0],
            "cpu_count": os.cpu_count(),
        },
        "ratios": results["ratios"],
        "reference_seconds": results["reference_seconds"],
    }
    BASELINE_PATH.write_text(
        json.dumps(baseline, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def run_check(update_baseline: bool = False) -> int:
    samples = [collect_results() for _ in range(COLLECT_RUNS)]
    if update_baseline and BASELINE_UPDATE_RUNS > COLLECT_RUNS:
        samples.extend(
            collect_results() for _ in range(BASELINE_UPDATE_RUNS - COLLECT_RUNS)
        )
    results = _median_results(samples)
    ratios: dict[str, float] = {}
    if not update_baseline:
        try:
            baseline = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(json.dumps(results, indent=2, sort_keys=True))
            print(
                f"No usable baseline at {BASELINE_PATH} ({exc}); run --update-baseline."
            )
            return 1
        if baseline.get("format") != BASELINE_FORMAT:
            print(json.dumps(results, indent=2, sort_keys=True))
            print(
                f"Baseline format {baseline.get('format')!r} is not {BASELINE_FORMAT} "
                "and cannot be compared; run --update-baseline."
            )
            return 1
        ratios = baseline.get("ratios", {})
        if compare(results["ratios"], ratios) and _within_retry_margin(
            results["ratios"], ratios
        ):
            # One noisy host phase can push a small ratio over the limit. A
            # second sample set is combined by median before reporting a fail.
            samples.extend(collect_results() for _ in range(COLLECT_RUNS))
            results = _median_results(samples)
    print(json.dumps(results, indent=2, sort_keys=True))
    if not results["offline_token_count"]:
        print("Offline token counting returned no tokens.")
        return 1

    if update_baseline:
        _write_baseline(results)
        print(f"Wrote baseline to {BASELINE_PATH}.")
        return 0

    problems = compare(results["ratios"], ratios)
    if problems:
        for problem in problems:
            print(f"Performance regression: {problem}")
        return 1
    print("Performance check passed.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="compare against the recorded baseline (the default behaviour)",
    )
    parser.add_argument(
        "--update-baseline",
        action="store_true",
        help="record the current measurements as the new baseline",
    )
    arguments = parser.parse_args(argv)
    if arguments.check and arguments.update_baseline:
        parser.error("--check cannot be combined with --update-baseline")
    return run_check(update_baseline=arguments.update_baseline)


if __name__ == "__main__":
    raise SystemExit(main())
