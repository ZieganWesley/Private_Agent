import logging

import pytest

from core.plugin_host import (
    PluginBudgetExceeded,
    PluginHost,
    PluginLoadError,
    PluginPermissionError,
    PluginState,
)
from core.plugins import PluginContext, PluginManifest, ResourceBudget


def _manifest(name: str = "example-plugin", **overrides) -> PluginManifest:
    kwargs = dict(name=name, version="1.0.0", kind="tool")
    kwargs.update(overrides)
    return PluginManifest(**kwargs)


class FakePlugin:
    def __init__(
        self,
        manifest=None,
        *,
        name: str = "example-plugin",
        validate_result=None,
        init_error=None,
        shutdown_error=None,
    ):
        self.manifest = manifest if manifest is not None else _manifest(name)
        self._validate_result = {} if validate_result is None else validate_result
        self._init_error = init_error
        self._shutdown_error = shutdown_error
        self.initialized = False
        self.shutdown_called = False
        self.validate_calls: list = []
        self.context = None

    def validate_config(self, raw_config):
        self.validate_calls.append(raw_config)
        if isinstance(self._validate_result, Exception):
            raise self._validate_result
        result = self._validate_result
        if result is None:
            return {}
        return result

    async def initialize(self, context):
        if self._init_error is not None:
            raise self._init_error
        self.initialized = True
        self.context = context

    async def shutdown(self):
        self.shutdown_called = True
        if self._shutdown_error is not None:
            raise self._shutdown_error


def test_register_and_list():
    host = PluginHost()
    plugin = FakePlugin()
    record = host.register(plugin)
    assert record.name == "example-plugin"
    assert record.state is PluginState.REGISTERED
    assert record.enabled is False
    assert [r.name for r in host.list_plugins()] == ["example-plugin"]
    assert host.get("example-plugin") is record


def test_duplicate_registration_raises():
    host = PluginHost()
    host.register(FakePlugin())
    with pytest.raises(ValueError, match="already registered"):
        host.register(FakePlugin())


def test_invalid_plugin_raises():
    host = PluginHost()
    with pytest.raises(ValueError, match="PluginManifest"):
        host.register(object())  # type: ignore[arg-type]


def test_load_success_stores_normalized_config():
    host = PluginHost()
    plugin = FakePlugin(validate_result={"enabled": True})
    host.register(plugin)
    record = host.load("example-plugin", {"x": 1})
    assert record.state is PluginState.LOADED
    assert record.enabled is True
    assert record.normalized_config == {"enabled": True}
    assert plugin.validate_calls == [{"x": 1}]


def test_load_failure_disables_and_raises():
    host = PluginHost()
    plugin = FakePlugin(validate_result=ValueError("bad config"))
    host.register(plugin)
    with pytest.raises(PluginLoadError, match="Failed to load"):
        host.load("example-plugin", {})
    record = host.get("example-plugin")
    assert record is not None
    assert record.state is PluginState.FAILED
    assert isinstance(record.error, ValueError)


def test_load_all_isolates_failures():
    host = PluginHost()
    good = FakePlugin(name="good")
    bad = FakePlugin(name="bad", validate_result=ValueError("nope"))
    host.register(good)
    host.register(bad)
    results = host.load_all({})
    states = {r.name: r.state for r in results}
    assert states["good"] is PluginState.LOADED
    assert states["bad"] is PluginState.FAILED


@pytest.mark.asyncio
async def test_initialize_success():
    host = PluginHost()
    plugin = FakePlugin()
    host.register(plugin)
    host.load("example-plugin")
    ctx = PluginContext(config={}, services={}, logger=logging.getLogger("t"))
    record = await host.initialize("example-plugin", ctx)
    assert record.state is PluginState.INITIALIZED
    assert plugin.initialized is True
    assert isinstance(plugin.context, PluginContext)


@pytest.mark.asyncio
async def test_initialize_failure_isolated():
    good = FakePlugin(name="good")
    bad = FakePlugin(name="bad", init_error=RuntimeError("boom"))
    host = PluginHost(
        context_factory=lambda m: PluginContext(
            config={}, services={}, logger=logging.getLogger("t")
        )
    )
    host.register(good)
    host.register(bad)
    host.load("good")
    host.load("bad")
    results = await host.initialize_all()
    states = {r.name: r.state for r in results}
    assert states["good"] is PluginState.INITIALIZED
    assert states["bad"] is PluginState.FAILED
    assert good.initialized is True


@pytest.mark.asyncio
async def test_initialize_requires_context_or_factory():
    host = PluginHost()
    plugin = FakePlugin()
    host.register(plugin)
    host.load("example-plugin")
    record = await host.initialize("example-plugin")
    assert record.state is PluginState.FAILED
    assert "context" in (record.disabled_reason or "")


@pytest.mark.asyncio
async def test_initialize_uses_context_factory():
    def factory(manifest):
        return PluginContext(
            config={"from": "factory"}, services={}, logger=logging.getLogger("t")
        )

    host = PluginHost(context_factory=factory)
    plugin = FakePlugin()
    host.register(plugin)
    host.load("example-plugin")
    record = await host.initialize("example-plugin")
    assert record.state is PluginState.INITIALIZED
    assert plugin.context.config == {"from": "factory"}


@pytest.mark.asyncio
async def test_shutdown_safe_after_partial_startup():
    plugin = FakePlugin(init_error=RuntimeError("boom"))
    host = PluginHost()
    host.register(plugin)
    host.load("example-plugin")
    await host.initialize("example-plugin")
    record = await host.shutdown("example-plugin")
    assert record.state is PluginState.DISABLED
    assert plugin.shutdown_called is True


@pytest.mark.asyncio
async def test_shutdown_all():
    host = PluginHost()
    p1 = FakePlugin(name="p1")
    p2 = FakePlugin(name="p2")
    host.register(p1)
    host.register(p2)
    host.load("p1")
    host.load("p2")
    await host.initialize_all(
        lambda m: PluginContext(config={}, services={}, logger=logging.getLogger("t"))
    )
    results = await host.shutdown_all()
    assert all(r.state is PluginState.DISABLED for r in results)
    assert p1.shutdown_called and p2.shutdown_called


def test_budget_max_calls():
    manifest = _manifest(resource_budget=ResourceBudget(max_calls=2))
    host = PluginHost()
    host.register(FakePlugin(manifest=manifest))
    host.load("example-plugin")
    host.acquire_call("example-plugin")
    host.acquire_call("example-plugin")
    with pytest.raises(PluginBudgetExceeded, match="max_calls"):
        host.acquire_call("example-plugin")
    host.reset_budget("example-plugin")
    host.acquire_call("example-plugin")  # ok after reset


def test_budget_output_bytes():
    manifest = _manifest(resource_budget=ResourceBudget(max_output_bytes=10))
    host = PluginHost()
    host.register(FakePlugin(manifest=manifest))
    host.load("example-plugin")
    host.record_output("example-plugin", 6)
    with pytest.raises(PluginBudgetExceeded, match="max_output_bytes"):
        host.record_output("example-plugin", 10)


def test_acquire_call_requires_enabled():
    host = PluginHost()
    host.register(FakePlugin())
    with pytest.raises(PluginLoadError, match="not enabled"):
        host.acquire_call("example-plugin")


def test_permission_check():
    manifest = _manifest(permissions=("network:loopback",))
    host = PluginHost()
    host.register(FakePlugin(manifest=manifest))
    host.load("example-plugin")
    assert host.check_permission("example-plugin", "network:loopback") is True
    assert host.check_permission("example-plugin", "filesystem:read") is False
    with pytest.raises(PluginPermissionError):
        host.require_permission("example-plugin", "filesystem:read")

    # wildcard + checker
    wild = _manifest(name="wild", permissions=("*",))
    host2 = PluginHost(permission_checker=lambda m, p: True)
    host2.register(FakePlugin(manifest=wild, name="wild"))
    host2.load("wild")
    assert host2.check_permission("wild", "anything") is True


def test_lifecycle_hooks_fire():
    host = PluginHost()
    events: list[str] = []
    host.add_lifecycle_hook(
        "registered", lambda r: events.append(f"registered:{r.name}")
    )
    host.add_lifecycle_hook("loaded", lambda r: events.append(f"loaded:{r.name}"))
    host.add_lifecycle_hook("all", lambda r: events.append(f"all:{r.name}"))
    plugin = FakePlugin()
    host.register(plugin)
    host.load("example-plugin")
    assert "registered:example-plugin" in events
    assert "loaded:example-plugin" in events
    assert any(e.startswith("all:") for e in events)


def test_sandbox_config_default():
    host = PluginHost()
    assert host.sandbox_enabled is True
    assert host.sandbox_config.allow_network is False
    from core.plugin_host import PluginSandboxConfig

    custom = PluginHost(sandbox_config=PluginSandboxConfig(enabled=False))
    assert custom.sandbox_enabled is False


def test_require_unknown_raises():
    host = PluginHost()
    with pytest.raises(KeyError):
        host.require("nope")
    assert host.get("nope") is None


def test_load_unknown_raises():
    host = PluginHost()
    with pytest.raises(KeyError):
        host.load("nope")
