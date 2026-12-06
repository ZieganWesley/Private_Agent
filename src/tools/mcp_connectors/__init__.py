"""MCP external tool connector plugins.

This package hosts plugins that connect external MCP servers and tools into
the Private Agent tool registry.  Each plugin subclasses
:class:`MCPConnectorPlugin` and registers itself via :func:`register_connector`.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any


@dataclass
class MCPConnectorPlugin:
    """Base class for an external MCP tool connector plugin."""

    name: str
    description: str = ""
    server_config: dict[str, Any] = field(default_factory=dict)
    enabled: bool = True

    def connect(self) -> list[Any]:
        """Connect to the external MCP server and return discovered tools."""
        return []

    def disconnect(self) -> None:
        """Disconnect from the external MCP server."""
        return None


class ConfiguredMCPConnector(MCPConnectorPlugin):
    """Connector plugin backed by ``tools.mcp.load_configured_mcp_tools``."""

    def connect(self) -> list[Any]:
        """Validate configuration synchronously; use ``await aconnect()`` to load tools."""
        if not self.enabled or not self.server_config:
            return []
        from tools.mcp import validate_mcp_server_config

        validate_mcp_server_config(self.name, self.server_config)
        return []

    async def aconnect(self) -> list[Any]:
        """Asynchronously connect and load tools from the configured MCP server."""
        if not self.enabled or not self.server_config:
            return []
        from tools.mcp import load_configured_mcp_tools

        return await load_configured_mcp_tools(self.name, self.server_config)

    def disconnect(self) -> None:
        from tools.mcp import close_mcp_sandbox_dirs

        close_mcp_sandbox_dirs()


_CONNECTORS_LOCK = threading.Lock()
_CONNECTORS: dict[str, MCPConnectorPlugin] = {}


def register_connector(plugin: MCPConnectorPlugin) -> None:
    """Register an external MCP connector plugin by name."""
    with _CONNECTORS_LOCK:
        _CONNECTORS[plugin.name] = plugin


def unregister_connector(name: str) -> bool:
    """Remove a registered connector plugin by name."""
    with _CONNECTORS_LOCK:
        return _CONNECTORS.pop(name, None) is not None


def get_connector(name: str) -> MCPConnectorPlugin | None:
    """Look up a registered connector plugin by name."""
    with _CONNECTORS_LOCK:
        return _CONNECTORS.get(name)


def list_connectors() -> list[str]:
    """Return the names of all registered connector plugins."""
    with _CONNECTORS_LOCK:
        return list(_CONNECTORS)


__all__ = [
    "ConfiguredMCPConnector",
    "MCPConnectorPlugin",
    "register_connector",
    "unregister_connector",
    "get_connector",
    "list_connectors",
]
