"""Unit coverage for the comparison logic behind ``scripts/perf_check.py``."""

from __future__ import annotations

import json

import pytest

import scripts.perf_check as perf_check


def test_ratio_rejects_a_zero_calibration():
    with pytest.raises(ValueError, match="positive"):
        perf_check.ratio(1.0, 0.0)


def test_ratio_expresses_seconds_in_calibration_units():
    assert perf_check.ratio(0.5, 2.0) == pytest.approx(0.25)


def test_interleaved_ratio_scales_out_a_slow_phase(monkeypatch):
    # Each pair times the calibration workload (1.0 s) and then four units of
    # benchmark work (0.1 s); the middle pair is twice as slow.  Both totals
    # scale, so the reported ratio stays at the pair-1 ratio.
    times = iter([0.0, 1.0, 1.0, 1.1, 1.1, 3.1, 3.1, 3.3, 3.3, 4.3, 4.3, 4.4])
    monkeypatch.setattr(perf_check.time, "perf_counter", lambda: next(times))
    workload_calls = []
    calibration_calls = []

    value, seconds = perf_check.interleaved_ratio(
        lambda units: workload_calls.append(units),
        lambda: calibration_calls.append(None),
        units_per_pair=4,
        pairs=3,
    )

    assert calibration_calls == [None, None, None]
    assert workload_calls == [4, 4, 4]
    assert value == pytest.approx(0.025)
    assert seconds == pytest.approx(1 / 30)


def _sample(rag_ratio, rag_seconds):
    return {
        "ratios": {
            "startup_import": 4.0,
            "rag_refresh": rag_ratio,
            "scroll_render": 0.01,
            "completion": 0.005,
            "tool_calculation": 0.02,
            "sandbox_validation": 0.03,
            "keystroke_latency": 0.004,
            "populated_repaint": 0.004,
        },
        "calibration_seconds": {"child_process": 0.2, "in_process": 0.1},
        "reference_seconds": {
            "startup_import": 1.0,
            "rag_refresh": rag_seconds,
            "scroll_render": 0.002,
            "completion": 0.001,
            "tool_calculation": 0.002,
            "sandbox_validation": 0.002,
            "keystroke_latency": 0.001,
            "populated_repaint": 0.001,
            "offline_token_count": 1.0,
            "power_profile_1000_ms": 4.0,
            "ribbon_responsive_150_ms": 3.0,
        },
        "offline_token_count": 601,
    }


def test_median_results_records_the_median_of_repeated_measurements():
    combined = perf_check._median_results(
        [_sample(0.05, 0.010), _sample(0.09, 0.020), _sample(0.07, 0.012)]
    )

    assert combined["ratios"]["rag_refresh"] == pytest.approx(0.07)
    assert combined["reference_seconds"]["rag_refresh"] == pytest.approx(0.012)
    assert combined["reference_seconds"]["power_profile_1000_ms"] == pytest.approx(4.0)
    assert combined["reference_seconds"]["ribbon_responsive_150_ms"] == pytest.approx(
        3.0
    )
    assert combined["offline_token_count"] == 601


@pytest.mark.parametrize(
    ("current", "expected"),
    [
        ({}, []),
        ({"scroll_render": 0.1}, []),
        ({"scroll_render": 0.121}, ["scroll_render"]),
        ({"completion": 0.0121}, ["completion"]),
        ({"startup_import": 12.1}, ["startup_import"]),
        ({"tool_calculation": 0.121}, ["tool_calculation"]),
        ({"sandbox_validation": 0.1}, []),
    ],
)
def test_compare_flags_growth_over_the_limit_per_benchmark(current, expected):
    baseline = {
        "startup_import": 10.0,
        "rag_refresh": 0.1,
        "scroll_render": 0.1,
        "completion": 0.01,
        "tool_calculation": 0.1,
        "sandbox_validation": 0.1,
    }

    problems = perf_check.compare(current, baseline)

    assert [problem.split(" grew")[0] for problem in problems] == expected


def test_borderline_growth_is_retryable_but_large_growth_is_not():
    baseline = {"rag_refresh": 0.04}

    assert perf_check._within_retry_margin({"rag_refresh": 0.048}, baseline) is True
    assert perf_check._within_retry_margin({"rag_refresh": 0.07}, baseline) is False


def test_calibration_corpus_uses_the_shared_work_root(tmp_path):
    perf_check._reset_calibration_corpus()
    original_root = perf_check._CALIBRATION_CORPUS_ROOT
    perf_check._CALIBRATION_CORPUS_ROOT = tmp_path / "calibration"
    try:
        files = perf_check._ensure_calibration_corpus()

        assert files
        assert all(path.parent == tmp_path / "calibration" for path in files)
    finally:
        perf_check._reset_calibration_corpus()
        perf_check._CALIBRATION_CORPUS_ROOT = original_root


def test_rag_refresh_uses_preloaded_contents_without_reading_files(
    tmp_path, monkeypatch
):
    import pathlib

    import rag.indexing as indexing
    import rag.retrieval as retrieval

    split_inputs: list[str] = []
    created: list[object] = []

    def fake_split(content, extension=""):
        split_inputs.append(content)
        return [content]

    class FakeRetriever:
        def __init__(self, vectorstore, documents):
            created.extend(documents)

    monkeypatch.setattr(indexing, "_split_into_chunks", fake_split)
    monkeypatch.setattr(retrieval, "HybridRAGRetriever", FakeRetriever)
    missing = pathlib.Path(tmp_path) / "missing.md"

    perf_check._rag_refresh([missing], {missing: "preloaded body"})

    assert split_inputs == ["preloaded body"]
    assert [document.page_content for document in created] == ["preloaded body"]


def test_main_accepts_check_and_rejects_combining_it_with_update(capsys):
    with pytest.raises(SystemExit) as excinfo:
        perf_check.main(["--check", "--update-baseline"])

    assert excinfo.value.code == 2
    assert (
        "--check cannot be combined with --update-baseline" in capsys.readouterr().err
    )


def test_adaptive_power_benchmark_reports_numeric_samples():
    result = perf_check.bench_adaptive_power_and_ribbon()

    assert set(result) == {"power_profile_1000_ms", "ribbon_responsive_150_ms"}
    assert all(isinstance(value, float) and value >= 0 for value in result.values())


def test_completion_benchmark_uses_the_current_disabled_command_policy():
    completer = perf_check._completion_completer()

    assert "/think" not in completer.commands
    assert "/thinking" in completer.commands
    assert "/thinking" in completer.disabled_commands
    assert "/effort" in completer.disabled_commands


def test_committed_baseline_covers_every_compared_benchmark():
    baseline = json.loads(perf_check.BASELINE_PATH.read_text(encoding="utf-8"))

    assert baseline["format"] == perf_check.BASELINE_FORMAT
    assert set(baseline["ratios"]) == set(perf_check.COMPARED_RATIOS)
    assert set(baseline["reference_seconds"]) >= set(perf_check.COMPARED_RATIOS)
    for value in baseline["ratios"].values():
        assert isinstance(value, (int, float)) and value > 0
