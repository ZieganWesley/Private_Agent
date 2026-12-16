"""Measure the memory used by the real CLI debug route.

The benchmark runs the shipped CLI in headless mode with ``--debug-model``.
The model is replaced by typed replies on standard input, while the normal
turn loop, tools, permissions, memory and JSON output path stay active.

Memory is recorded with independent methods:

* ``ru_maxrss_kb`` — the kernel's peak resident set size for the child.
* ``vmhwm_kb`` and ``vmpeak_kb`` — peak resident and virtual memory read from
  ``/proc/self/status`` (Linux only).
* ``tracemalloc_peak_bytes`` and ``tracemalloc_current_bytes`` — Python heap
  allocations while ``tracemalloc`` is tracing a separate run from startup to
  exit.
* ``allocated_blocks`` and ``modules_loaded`` — interpreter object and import
  counts at exit.

The baseline stores medians per scenario in ``scripts/memory_baseline.json``.
``--check`` fails when functional results change or a memory metric grows by
more than ``GROWTH_LIMIT`` (35%).

Usage:
    python scripts/bench_debug_route.py
    python scripts/bench_debug_route.py --check
    python scripts/bench_debug_route.py --update-baseline
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import pathlib
import platform
import statistics
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[1]
BASELINE_PATH = pathlib.Path(__file__).with_name("memory_baseline.json")
BASELINE_FORMAT = 1
GROWTH_LIMIT = 0.35
CHECK_RUNS = 2
UPDATE_RUNS = 3
PROBE_MARKER = "BENCH_DEBUG_ROUTE_RESULT:"
CHAT_REPLY = "Hello from the debug model."
TOOL_REPLY = "The result is 4."
TOOL_INPUT = 'TOOL: calculate {"expression": "2+2"}\n' + TOOL_REPLY + "\n"


@dataclass(frozen=True)
class Scenario:
    """One headless debug-model run."""

    name: str
    cli_args: tuple[str, ...]
    stdin_text: str
    expected_response: str
    json_output: bool = False


SCENARIOS = (
    Scenario(
        name="headless_chat",
        cli_args=("--debug-model", "-p", "hello", "--permission-mode", "auto"),
        stdin_text=CHAT_REPLY + "\n",
        expected_response=CHAT_REPLY,
    ),
    Scenario(
        name="headless_tool",
        cli_args=("--debug-model", "-p", "what is 2+2", "--permission-mode", "auto"),
        stdin_text=TOOL_INPUT,
        expected_response=TOOL_REPLY,
    ),
    Scenario(
        name="headless_tool_json",
        cli_args=(
            "--debug-model",
            "-p",
            "what is 2+2",
            "--permission-mode",
            "auto",
            "--output",
            "json",
        ),
        stdin_text=TOOL_INPUT,
        expected_response=TOOL_REPLY,
        json_output=True,
    ),
)

MEMORY_METRICS = (
    "ru_maxrss_kb",
    "vmhwm_kb",
    "vmpeak_kb",
    "tracemalloc_peak_bytes",
    "tracemalloc_current_bytes",
    "allocated_blocks",
    "modules_loaded",
)
EXACT_METRICS = ("exit_code", "response_chars", "json_events")


def _read_proc_status() -> dict[str, int]:
    """Return selected Vm* fields in kB from /proc/self/status when present."""
    fields: dict[str, int] = {}
    try:
        text = pathlib.Path("/proc/self/status").read_text(encoding="utf-8")
    except OSError:
        return fields
    for line in text.splitlines():
        name, _, value = line.partition(":")
        key = {
            "VmHWM": "vmhwm_kb",
            "VmPeak": "vmpeak_kb",
            "VmRSS": "vmrss_kb",
        }.get(name)
        if key is None:
            continue
        parts = value.strip().split()
        if parts and parts[0].isdigit():
            fields[key] = int(parts[0])
    return fields


def _run_probe(argv: list[str]) -> int:
    """Run the real CLI inside this process and print one JSON metric line.

    Invoked as a child process by :func:`run_once`. The marker line goes to
    standard output after the CLI finishes so the parent can separate the
    CLI's own text and JSON output from the measurements.
    """
    tracing = "--tracemalloc" in argv
    cli_args = [arg for arg in argv if arg != "--tracemalloc"]
    tracker = None
    if tracing:
        import tracemalloc

        tracker = tracemalloc
        tracker.start()
    import resource

    metrics: dict[str, Any] = {"exit_code": 0}
    error: str | None = None
    try:
        import cli

        sys.argv = ["private-agent", *cli_args]
        try:
            cli.main()
        except SystemExit as exc:
            code = exc.code
            metrics["exit_code"] = int(code) if isinstance(code, int) else 1
    except BaseException as exc:  # noqa: BLE001 - always report metrics then fail
        import traceback

        traceback.print_exc()
        metrics["exit_code"] = 1
        error = f"{type(exc).__name__}: {exc}"

    ru_maxrss = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    if sys.platform == "darwin":
        # macOS reports ru_maxrss in bytes; the other supported platforms use kB.
        ru_maxrss //= 1024
    metrics["ru_maxrss_kb"] = ru_maxrss
    metrics.update(_read_proc_status())
    if tracker is not None:
        current, peak = tracker.get_traced_memory()
        metrics["tracemalloc_current_bytes"] = int(current)
        metrics["tracemalloc_peak_bytes"] = int(peak)
        tracker.stop()
    metrics["allocated_blocks"] = int(sys.getallocatedblocks())
    metrics["modules_loaded"] = len(sys.modules)
    if error is not None:
        metrics["error"] = error
    sys.stdout.write("\n" + PROBE_MARKER + json.dumps(metrics) + "\n")
    sys.stdout.flush()
    return int(metrics["exit_code"])


def _child_environment(home: pathlib.Path, workspace: pathlib.Path) -> dict[str, str]:
    """Return an isolated environment with no inherited private-agent flags."""
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("PRIVATE_AGENT_")
    }
    environment.pop("COLUMNS", None)
    environment.pop("LINES", None)
    environment.pop("PYTHONHASHSEED", None)
    environment.update(
        {
            "HOME": str(home),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "PYTHONPATH": str(ROOT / "src"),
            "TERM": "dumb",
            "NO_COLOR": "1",
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
        }
    )
    return environment


def _parse_probe_output(stdout: str) -> tuple[str, dict[str, Any]]:
    """Split the probe's metric line from the CLI output before it."""
    lines = stdout.splitlines()
    for index in range(len(lines) - 1, -1, -1):
        if lines[index].startswith(PROBE_MARKER):
            payload = json.loads(lines[index][len(PROBE_MARKER) :])
            return "\n".join(lines[:index]), payload
    raise RuntimeError(f"The debug-route probe printed no metric line:\n{stdout}")


def _validate_output(
    scenario: Scenario, output: str, metrics: dict[str, Any]
) -> tuple[int, int]:
    """Check the functional result and return ``(response_chars, json_events)``."""
    if metrics.get("exit_code") != 0:
        raise RuntimeError(
            f"{scenario.name} exited with {metrics.get('exit_code')}: "
            f"{metrics.get('error', '')}"
        )
    if metrics.get("error"):
        raise RuntimeError(f"{scenario.name} failed: {metrics['error']}")
    if scenario.json_output:
        events = []
        for line in output.splitlines():
            stripped = line.strip()
            if not stripped.startswith("{"):
                continue
            try:
                events.append(json.loads(stripped))
            except json.JSONDecodeError:
                continue
        if not events:
            raise RuntimeError(f"{scenario.name} emitted no JSON events")
        if any(event.get("schema_version") != 1 for event in events):
            raise RuntimeError(f"{scenario.name} emitted an unversioned JSON event")
        responses = [event["response"] for event in events if "response" in event]
        if not responses:
            raise RuntimeError(f"{scenario.name} emitted no final response event")
        response = str(responses[-1])
        if response != scenario.expected_response:
            raise RuntimeError(
                f"{scenario.name} JSON response was {response!r}, "
                f"expected {scenario.expected_response!r}"
            )
        return len(response), len(events)
    if scenario.expected_response not in output:
        raise RuntimeError(
            f"{scenario.name} output did not contain "
            f"{scenario.expected_response!r}:\n{output}"
        )
    return len(scenario.expected_response), 0


def run_once(scenario: Scenario, *, trace_python: bool) -> dict[str, Any]:
    """Run one scenario in a fresh child and return its measurements."""
    with tempfile.TemporaryDirectory(prefix="private-agent-bench-") as temporary:
        root = pathlib.Path(temporary)
        home = root / "home"
        workspace = root / "workspace"
        home.mkdir()
        workspace.mkdir()
        environment = _child_environment(home, workspace)
        argv = [
            sys.executable,
            str(pathlib.Path(__file__).resolve()),
            "--probe",
            *(["--tracemalloc"] if trace_python else []),
            *scenario.cli_args,
            "--workspace",
            str(workspace),
        ]
        completed = subprocess.run(
            argv,
            input=scenario.stdin_text,
            capture_output=True,
            text=True,
            cwd=ROOT,
            env=environment,
            timeout=180,
        )
    cli_output, metrics = _parse_probe_output(completed.stdout)
    if completed.returncode != 0:
        raise RuntimeError(
            f"{scenario.name} probe exited with {completed.returncode}: "
            f"{completed.stderr[-2000:]}"
        )
    response_chars, json_events = _validate_output(scenario, cli_output, metrics)
    metrics["response_chars"] = response_chars
    metrics["json_events"] = json_events
    return metrics


def measure_scenario(scenario: Scenario, runs: int) -> dict[str, Any]:
    """Measure one scenario with and without tracemalloc and take medians."""
    plain = [run_once(scenario, trace_python=False) for _ in range(runs)]
    traced = [run_once(scenario, trace_python=True) for _ in range(runs)]
    combined: dict[str, Any] = {}
    for key in MEMORY_METRICS:
        values = [
            sample[key]
            for sample in (*plain, *traced)
            if isinstance(sample.get(key), (int, float))
        ]
        if values:
            combined[key] = int(statistics.median(values))
    for key in EXACT_METRICS:
        values = {sample.get(key) for sample in (*plain, *traced)}
        if len(values) != 1:
            raise RuntimeError(
                f"{scenario.name} produced inconsistent {key} values: {sorted(values)}"
            )
        combined[key] = values.pop()
    return combined


def collect(runs: int) -> dict[str, Any]:
    """Measure every scenario and return a baseline-shaped payload."""
    return {
        "format": BASELINE_FORMAT,
        "description": (
            "Median memory measurements of the real CLI debug route "
            "(--debug-model, headless). Each scenario runs in a fresh child "
            "process; tracemalloc is enabled in a separate run. "
            "ru_maxrss/vmhwm/vmpeak are process peaks in kB; "
            "tracemalloc values are Python heap bytes; allocated_blocks and "
            "modules_loaded are interpreter counts at exit."
        ),
        "measured_at": datetime.date.today().isoformat(),
        "hardware": {
            "platform": platform.platform(),
            "python": sys.version.split()[0],
            "cpu_count": os.cpu_count(),
        },
        "growth_limit": GROWTH_LIMIT,
        "scenarios": {
            scenario.name: measure_scenario(scenario, runs) for scenario in SCENARIOS
        },
    }


def compare(current: dict[str, Any], baseline: dict[str, Any]) -> list[str]:
    """Return functional mismatches and memory regressions."""
    problems: list[str] = []
    baseline_scenarios = baseline.get("scenarios", {})
    current_scenarios = current.get("scenarios", {})
    missing = sorted(set(baseline_scenarios) - set(current_scenarios))
    if missing:
        problems.append(f"missing scenarios: {', '.join(missing)}")
    for name, previous in baseline_scenarios.items():
        now = current_scenarios.get(name)
        if not now:
            continue
        for key in EXACT_METRICS:
            if key in previous and now.get(key) != previous[key]:
                problems.append(
                    f"{name}.{key} is {now.get(key)!r}, baseline is {previous[key]!r}"
                )
        for key in MEMORY_METRICS:
            if key not in previous or key not in now:
                continue
            limit = previous[key] * (1 + GROWTH_LIMIT)
            if now[key] > limit:
                problems.append(
                    f"{name}.{key} grew from {previous[key]:,} to {now[key]:,} "
                    f"(limit {GROWTH_LIMIT:.0%})"
                )
    return problems


def _write_baseline(payload: dict[str, Any]) -> None:
    BASELINE_PATH.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def main(argv: list[str] | None = None) -> int:
    arguments_list = list(sys.argv[1:] if argv is None else argv)
    if arguments_list and arguments_list[0] == "--probe":
        return _run_probe(arguments_list[1:])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="compare against scripts/memory_baseline.json (default)",
    )
    parser.add_argument(
        "--update-baseline",
        action="store_true",
        help="measure and write scripts/memory_baseline.json",
    )
    arguments = parser.parse_args(arguments_list)
    if arguments.check and arguments.update_baseline:
        parser.error("--check cannot be combined with --update-baseline")
    runs = UPDATE_RUNS if arguments.update_baseline else CHECK_RUNS
    payload = collect(runs)
    print(json.dumps(payload, indent=2, sort_keys=True))
    if arguments.update_baseline:
        _write_baseline(payload)
        print(f"Wrote baseline to {BASELINE_PATH}.")
        return 0
    try:
        baseline = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"No usable baseline at {BASELINE_PATH} ({exc}); run --update-baseline.")
        return 1
    if baseline.get("format") != BASELINE_FORMAT:
        print(
            f"Baseline format {baseline.get('format')!r} is not {BASELINE_FORMAT} "
            "and cannot be compared; run --update-baseline."
        )
        return 1
    problems = compare(payload, baseline)
    if problems:
        for problem in problems:
            print(f"Memory regression: {problem}")
        return 1
    print("Debug-route memory check passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
