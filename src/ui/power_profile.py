"""Adaptive power profile controller driven by active modules and recent usage.

Instead of locking the application into a single fixed polling or refresh rate,
``AdaptivePowerManager`` scales responsiveness up when heavy or interactive
modules are active (turn execution, token streaming, directory picker, or
recent user input) and steps down smoothly into balanced and powersave tiers
as modules become inactive and idle time grows.
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass

from .theme import REDUCED_MOTION_ENV

_INTERACTIVE_BURST_SECONDS = 2.0
_WARM_IDLE_SECONDS = 15.0

_HIGH_ACTIVITY_MODULES = frozenset({"turn", "streaming", "picker", "status_spinner"})


@dataclass(frozen=True, slots=True)
class PowerProfile:
    """Computed duty-cycle parameters for the current application state."""

    mode: str  # "performance" | "balanced" | "powersave"
    select_timeout: float
    stream_refresh_interval: float
    pause_poll_interval: float
    resize_fallback_interval: float
    worker_cap: int


_PERFORMANCE = PowerProfile(
    mode="performance",
    select_timeout=0.05,
    stream_refresh_interval=1.0 / 24.0,
    pause_poll_interval=0.04,
    resize_fallback_interval=0.15,
    worker_cap=4,
)

_BALANCED = PowerProfile(
    mode="balanced",
    select_timeout=0.15,
    stream_refresh_interval=1.0 / 15.0,
    pause_poll_interval=0.10,
    resize_fallback_interval=0.50,
    worker_cap=2,
)

_POWERSAVE = PowerProfile(
    mode="powersave",
    select_timeout=0.50,
    stream_refresh_interval=0.25,
    pause_poll_interval=0.35,
    resize_fallback_interval=1.0,
    worker_cap=1,
)


class AdaptivePowerManager:
    """Thread-safe power-state tracker for active modules and user activity."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active_modules: set[str] = set()
        self._last_activity: float = time.monotonic()

    def set_module_active(self, module: str, active: bool) -> None:
        """Register whether ``module`` is currently doing active work."""
        now = time.monotonic()
        with self._lock:
            if active:
                self._active_modules.add(module)
                self._last_activity = now
            else:
                self._active_modules.discard(module)

    def mark_activity(self, _source: str = "input") -> None:
        """Record user or stream activity to keep interactive responsiveness."""
        now = time.monotonic()
        with self._lock:
            self._last_activity = now

    def active_modules(self) -> frozenset[str]:
        """Return a snapshot of currently active module names."""
        with self._lock:
            return frozenset(self._active_modules)

    def current_profile(self, *, now: float | None = None) -> PowerProfile:
        """Compute the active ``PowerProfile`` from modules and idle duration."""
        reduced_motion = bool(os.environ.get(REDUCED_MOTION_ENV))
        ts = time.monotonic() if now is None else now
        with self._lock:
            active = frozenset(self._active_modules)
            idle_for = max(0.0, ts - self._last_activity)

        if active & _HIGH_ACTIVITY_MODULES:
            if reduced_motion:
                return PowerProfile(
                    mode="balanced",
                    select_timeout=_PERFORMANCE.select_timeout,
                    stream_refresh_interval=_POWERSAVE.stream_refresh_interval,
                    pause_poll_interval=_BALANCED.pause_poll_interval,
                    resize_fallback_interval=_BALANCED.resize_fallback_interval,
                    worker_cap=_PERFORMANCE.worker_cap,
                )
            return _PERFORMANCE

        if active or idle_for < _INTERACTIVE_BURST_SECONDS:
            if reduced_motion:
                return _BALANCED
            return _PERFORMANCE if idle_for < _INTERACTIVE_BURST_SECONDS else _BALANCED

        if idle_for < _WARM_IDLE_SECONDS:
            return _BALANCED

        return _POWERSAVE

    def select_timeout(self, *, live: bool = False) -> float:
        """Return adaptive ``select`` timeout for stdin keystroke loops."""
        profile = self.current_profile()
        if live:
            return min(profile.select_timeout, 0.08)
        return profile.select_timeout

    def stream_refresh_interval(self) -> float:
        """Return minimum seconds between live transcript repaints."""
        return self.current_profile().stream_refresh_interval

    def pause_poll_interval(self) -> float:
        """Return adaptive sleep/wait interval while paused."""
        return self.current_profile().pause_poll_interval

    def resize_fallback_interval(self) -> float:
        """Return fallback interval when SIGWINCH is unavailable."""
        return self.current_profile().resize_fallback_interval

    def worker_threads(self, cpu_count: int | None = None) -> int:
        """Return adaptive thread-pool size capped by current power profile."""
        cpus = max(1, cpu_count or os.cpu_count() or 1)
        return max(1, min(cpus, self.current_profile().worker_cap))


POWER_MANAGER = AdaptivePowerManager()

__all__ = [
    "AdaptivePowerManager",
    "POWER_MANAGER",
    "PowerProfile",
]
