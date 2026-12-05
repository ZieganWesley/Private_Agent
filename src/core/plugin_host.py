"""Plugin host: explicit selection, lifecycle, budgets and isolation.

This module does not discover or import plugins. Callers pass already-loaded
objects implementing the ``Plugin`` contract; the host validates manifests,
enforces resource budgets and permissions, and isolates lifecycle failures so
one plugin cannot take down the host or sibling plugins.
"""

from __future__ import annotations

import contextlib
import logging
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from .plugins import Plugin, PluginContext, PluginManifest, ResourceBudget

logger = logging.getLogger(__name__)

__all__ = [
    "PluginBudgetExceeded",
    "PluginHost",
    "PluginLoadError",
    "PluginPermissionError",
    "PluginRecord",
    "PluginSandboxConfig",
    "PluginState",
]


class PluginState(StrEnum):
    REGISTERED = "registered"
    LOADED = "loaded"
    INITIALIZED = "initialized"
    FAILED = "failed"
    DISABLED = "disabled"


class PluginLoadError(RuntimeError):
    """Raised when a plugin fails to load or validate its configuration."""


class PluginBudgetExceeded(RuntimeError):
    """Raised when a plugin exceeds its declared resource budget."""


class PluginPermissionError(PermissionError):
    """Raised when a plugin lacks a required permission."""


@dataclass
class PluginSandboxConfig:
    """Sandbox knobs a host applies around plugin execution."""

    enabled: bool = True
    allow_filesystem: bool = False
    allow_network: bool = False
    allowed_roots: tuple[str, ...] = ()


@dataclass
class PluginRecord:
    """Mutable bookkeeping for one registered plugin."""

    name: str
    manifest: PluginManifest
    plugin: Plugin
    state: PluginState = PluginState.REGISTERED
    normalized_config: Mapping[str, Any] | None = None
    error: BaseException | None = None
    disabled_reason: str = ""
    call_count: int = 0
    output_bytes: int = 0

    @property
    def enabled(self) -> bool:
        return self.state in (PluginState.LOADED, PluginState.INITIALIZED)


@dataclass
class PluginHost:
    """Host for explicitly selected plugins.

    The host never discovers or imports plugins; callers register already
    constructed objects. It enforces manifests, budgets and permissions and
    isolates lifecycle failures.
    """

    context_factory: Callable[[PluginManifest], PluginContext] | None = None
    permission_checker: Callable[[PluginManifest, str], bool] | None = None
    sandbox_config: PluginSandboxConfig = field(default_factory=PluginSandboxConfig)
    logger: logging.Logger = field(default_factory=lambda: logging.getLogger(__name__))
    _records: dict[str, PluginRecord] = field(
        default_factory=dict, init=False, repr=False
    )
    _lifecycle_hooks: dict[str, list[Callable[[PluginRecord], None]]] = field(
        default_factory=dict, init=False, repr=False
    )
    _lock: threading.RLock = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._lock = threading.RLock()

    # -- registration ------------------------------------------------------

    def register(self, plugin: Plugin) -> PluginRecord:
        manifest = getattr(plugin, "manifest", None)
        if not isinstance(manifest, PluginManifest):
            raise ValueError("Plugin must expose a PluginManifest as .manifest")
        with self._lock:
            if manifest.name in self._records:
                raise ValueError(f"Plugin already registered: {manifest.name}")
            record = PluginRecord(name=manifest.name, manifest=manifest, plugin=plugin)
            self._records[manifest.name] = record
            self._fire("registered", record)
            return record

    def register_many(self, plugins: Sequence[Plugin]) -> list[PluginRecord]:
        return [self.register(plugin) for plugin in plugins]

    def get(self, name: str) -> PluginRecord | None:
        with self._lock:
            return self._records.get(name)

    def require(self, name: str) -> PluginRecord:
        record = self.get(name)
        if record is None:
            raise KeyError(f"Unknown plugin: {name}")
        return record

    def list_plugins(self) -> list[PluginRecord]:
        with self._lock:
            return list(self._records.values())

    # -- loading -----------------------------------------------------------

    def load(
        self, name: str, raw_config: Mapping[str, Any] | None = None
    ) -> PluginRecord:
        record = self.require(name)
        plugin = record.plugin
        try:
            normalized = plugin.validate_config(raw_config or {})
        except Exception as exc:  # noqa: BLE001 - isolate load failures
            record.state = PluginState.FAILED
            record.error = exc
            record.disabled_reason = f"load failed: {exc}"
            self._fire("load_failed", record)
            raise PluginLoadError(f"Failed to load plugin {name!r}: {exc}") from exc
        if isinstance(normalized, Mapping):
            record.normalized_config = normalized
        else:
            record.normalized_config = {"value": normalized}
        record.state = PluginState.LOADED
        record.error = None
        record.disabled_reason = ""
        self._fire("loaded", record)
        return record

    def load_all(
        self, raw_configs: Mapping[str, Mapping[str, Any]] | None = None
    ) -> list[PluginRecord]:
        configs = raw_configs or {}
        results: list[PluginRecord] = []
        for name in list(self._records):
            with contextlib.suppress(PluginLoadError):
                self.load(name, configs.get(name))
            results.append(self.require(name))
        return results

    # -- lifecycle ---------------------------------------------------------

    async def initialize(
        self, name: str, context: PluginContext | None = None
    ) -> PluginRecord:
        record = self.require(name)
        if record.state == PluginState.REGISTERED:
            try:
                self.load(name, None)
            except PluginLoadError:
                return record
            record = self.require(name)
        if record.state != PluginState.LOADED:
            return record
        ctx = context
        if ctx is None:
            if self.context_factory is None:
                record.state = PluginState.FAILED
                record.error = RuntimeError(
                    "No context provided and no context_factory configured"
                )
                record.disabled_reason = "missing context"
                self._fire("initialize_failed", record)
                return record
            try:
                ctx = self.context_factory(record.manifest)
            except Exception as exc:  # noqa: BLE001 - context factory failure is isolated
                record.state = PluginState.FAILED
                record.error = exc
                record.disabled_reason = f"context factory failed: {exc}"
                self._fire("initialize_failed", record)
                self.logger.exception("Plugin %s context factory failed", name)
                return record
        try:
            await record.plugin.initialize(ctx)
        except Exception as exc:  # noqa: BLE001 - isolate init failures
            record.state = PluginState.FAILED
            record.error = exc
            record.disabled_reason = f"initialize failed: {exc}"
            self._fire("initialize_failed", record)
            self.logger.exception("Plugin %s failed to initialize", name)
            return record
        record.state = PluginState.INITIALIZED
        record.error = None
        record.disabled_reason = ""
        self._fire("initialized", record)
        return record

    async def initialize_all(
        self,
        context_factory: Callable[[PluginManifest], PluginContext] | None = None,
    ) -> list[PluginRecord]:
        if context_factory is not None and self.context_factory is None:
            self.context_factory = context_factory
        results: list[PluginRecord] = []
        for name in list(self._records):
            results.append(await self.initialize(name, None))
        return results

    async def shutdown(self, name: str) -> PluginRecord:
        record = self.require(name)
        if record.state in (PluginState.DISABLED,):
            return record
        try:
            await record.plugin.shutdown()
        except Exception as exc:  # noqa: BLE001 - shutdown failures are isolated
            record.error = exc
            self.logger.exception("Plugin %s failed during shutdown", name)
        record.state = PluginState.DISABLED
        record.disabled_reason = record.disabled_reason or "shutdown"
        self._fire("shutdown", record)
        return record

    async def shutdown_all(self) -> list[PluginRecord]:
        results: list[PluginRecord] = []
        for name in list(self._records):
            results.append(await self.shutdown(name))
        return results

    # -- permissions & budgets --------------------------------------------

    def check_permission(self, name: str, permission: str) -> bool:
        record = self.require(name)
        if (
            permission in record.manifest.permissions
            or "*" in record.manifest.permissions
        ):
            return True
        if self.permission_checker is not None:
            return bool(self.permission_checker(record.manifest, permission))
        return False

    def require_permission(self, name: str, permission: str) -> None:
        if not self.check_permission(name, permission):
            raise PluginPermissionError(
                f"Plugin {name!r} lacks permission {permission!r}"
            )

    def acquire_call(self, name: str) -> None:
        record = self.require(name)
        if not record.enabled:
            raise PluginLoadError(f"Plugin is not enabled: {name}")
        budget: ResourceBudget = record.manifest.resource_budget
        if record.call_count >= budget.max_calls:
            raise PluginBudgetExceeded(
                f"Plugin {name!r} exceeded max_calls ({budget.max_calls})"
            )
        record.call_count += 1

    def record_output(self, name: str, num_bytes: int) -> None:
        record = self.require(name)
        record.output_bytes += max(0, int(num_bytes))
        budget: ResourceBudget = record.manifest.resource_budget
        if record.output_bytes > budget.max_output_bytes:
            raise PluginBudgetExceeded(
                f"Plugin {name!r} exceeded max_output_bytes ({budget.max_output_bytes})"
            )

    def reset_budget(self, name: str) -> None:
        record = self.require(name)
        record.call_count = 0
        record.output_bytes = 0

    @property
    def sandbox_enabled(self) -> bool:
        return bool(self.sandbox_config.enabled)

    # -- lifecycle hooks ---------------------------------------------------

    def add_lifecycle_hook(
        self, event: str, callback: Callable[[PluginRecord], None]
    ) -> None:
        with self._lock:
            self._lifecycle_hooks.setdefault(event, []).append(callback)

    def _fire(self, event: str, record: PluginRecord) -> None:
        for callback in list(self._lifecycle_hooks.get(event, [])):
            try:
                callback(record)
            except Exception:  # noqa: BLE001 - lifecycle hooks must not break the host
                self.logger.exception(
                    "Lifecycle hook failed for %s/%s", event, record.name
                )
        # Also fire a generic "all" hook for observers.
        if event != "all":
            for callback in list(self._lifecycle_hooks.get("all", [])):
                try:
                    callback(record)
                except Exception:  # noqa: BLE001 - lifecycle hooks must not break the host
                    self.logger.exception(
                        "Lifecycle hook failed for all/%s", record.name
                    )
