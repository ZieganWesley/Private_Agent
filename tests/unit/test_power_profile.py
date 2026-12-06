"""Unit tests for adaptive power profile transitions."""

from __future__ import annotations

import time

from ui.power_profile import AdaptivePowerManager


def test_power_profile_scales_from_active_modules_to_idle_powersave(monkeypatch):
    monkeypatch.delenv("PRIVATE_AGENT_REDUCED_MOTION", raising=False)
    pm = AdaptivePowerManager()

    # Freshly initialized -> interactive burst (performance).
    now = time.monotonic()
    assert pm.current_profile(now=now).mode == "performance"

    # After 3s idle with no active modules -> balanced.
    assert pm.current_profile(now=now + 3.0).mode == "balanced"

    # After 20s idle with no active modules -> powersave.
    idle_profile = pm.current_profile(now=now + 20.0)
    assert idle_profile.mode == "powersave"
    assert idle_profile.select_timeout >= 0.4
    assert idle_profile.worker_cap == 1

    # Activating a heavy module immediately promotes back to performance.
    pm.set_module_active("streaming", True)
    assert pm.current_profile(now=now + 20.0).mode == "performance"
    assert pm.worker_threads(cpu_count=8) == 4

    # Deactivating returns to idle progression.
    pm.set_module_active("streaming", False)
    assert pm.current_profile(now=time.monotonic() + 20.0).mode == "powersave"


def test_reduced_motion_caps_refresh_even_when_streaming(monkeypatch):
    monkeypatch.setenv("PRIVATE_AGENT_REDUCED_MOTION", "1")
    pm = AdaptivePowerManager()
    pm.set_module_active("turn", True)

    profile = pm.current_profile()
    assert profile.mode == "balanced"
    assert profile.stream_refresh_interval >= 0.2
