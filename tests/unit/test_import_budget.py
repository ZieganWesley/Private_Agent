"""Tests for the CI import-time budget parser and measurement."""

from __future__ import annotations

import pytest

from scripts.check_import_budget import (
    BUDGET_SECONDS,
    MACOS_BUDGET_SECONDS,
    budget_seconds,
    measured_import_seconds,
    median_seconds,
)


def test_measured_import_seconds_uses_the_slowest_cumulative_import():
    output = "\n".join(
        (
            "import time:        10 |         10 | sys",
            "import time:    500000 |     500000 | agent",
            "import time:   2000000 |    2000000 | cli",
        )
    )

    assert measured_import_seconds(output) == pytest.approx(2.0)


def test_measured_import_seconds_is_none_without_timing_lines():
    assert measured_import_seconds("Traceback (most recent call last): ...") is None
    assert measured_import_seconds("") is None


def test_median_seconds_ignores_a_single_slow_run():
    assert median_seconds([0.9, 0.7, 5.0, 0.8, 0.75]) == pytest.approx(0.8)


def test_budget_uses_the_linux_limit_on_non_macos_platforms():
    assert budget_seconds("linux") == pytest.approx(BUDGET_SECONDS)
    assert budget_seconds("linux2") == pytest.approx(BUDGET_SECONDS)
    assert budget_seconds("win32") == pytest.approx(BUDGET_SECONDS)


def test_budget_gives_macos_its_own_limit_with_headroom():
    assert budget_seconds("darwin") == pytest.approx(MACOS_BUDGET_SECONDS)
    # The Intel runner starts Python slower than Linux; keep at least 50%
    # headroom over the Linux limit so the check still runs there.
    assert MACOS_BUDGET_SECONDS >= BUDGET_SECONDS * 1.5


def test_budget_keeps_headroom_below_the_old_limit():
    # The slowest import observed on CI was ~1.2 s; 1.5 s keeps at least
    # 25% headroom while a near-doubling regression fails the gate.
    assert BUDGET_SECONDS < 2.0
    assert BUDGET_SECONDS >= 1.2 * 1.25
