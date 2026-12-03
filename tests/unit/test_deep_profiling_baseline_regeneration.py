"""Coverage for regenerating ``deep_profiling_baseline.json``.

The baseline must not be edited by hand: these tests exercise the documented
regeneration path and make sure it reproduces the committed metrics and is
idempotent.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import scripts.deep_profiling_baseline as regen


def test_collect_metrics_matches_committed_baseline():
    baseline = json.loads(regen.BASELINE_PATH.read_text(encoding="utf-8"))
    assert regen.collect_metrics() == baseline["metrics"]


def test_write_baseline_round_trips_to_temp_path(tmp_path):
    destination = tmp_path / "deep_profiling_baseline.json"
    returned = regen.write_baseline(destination)

    assert returned == destination
    written = json.loads(destination.read_text(encoding="utf-8"))
    committed = json.loads(regen.BASELINE_PATH.read_text(encoding="utf-8"))
    assert written["format"] == committed["format"]
    assert written["metrics"] == committed["metrics"]


def test_regenerate_is_idempotent(tmp_path):
    destination = tmp_path / "deep_profiling_baseline.json"
    regen.write_baseline(destination)
    first = destination.read_text(encoding="utf-8")
    regen.write_baseline(destination)
    second = destination.read_text(encoding="utf-8")
    assert first == second


def test_check_baseline_reports_up_to_date():
    assert regen.check_baseline(regen.BASELINE_PATH) == 0


def test_cli_regenerate_writes_file(tmp_path):
    destination = tmp_path / "baseline.json"
    result = subprocess.run(
        [
            sys.executable,
            str(Path("scripts/regenerate_deep_profiling_baseline.py").resolve()),
            "--output",
            str(destination),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert destination.exists()
    assert (
        json.loads(destination.read_text(encoding="utf-8"))["metrics"]
        == json.loads(regen.BASELINE_PATH.read_text(encoding="utf-8"))["metrics"]
    )


def test_cli_check_mode_does_not_write(tmp_path):
    destination = tmp_path / "missing.json"
    result = subprocess.run(
        [
            sys.executable,
            str(Path("scripts/regenerate_deep_profiling_baseline.py").resolve()),
            "--output",
            str(destination),
            "--check",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert not destination.exists()


def test_test_module_helpers_are_available():
    from tests.unit.test_deep_profiling import (
        collect_deep_profiling_metrics,
        regenerate_deep_profiling_baseline,
    )

    assert collect_deep_profiling_metrics() == regen.collect_metrics()
    # Regenerating into a temp file via the test-module helper works too.
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "baseline.json"
        regenerate_deep_profiling_baseline(path)
        assert path.exists()
