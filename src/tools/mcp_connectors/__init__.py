"""MCP external tool connector plugins.

This package hosts plugins that connect external MCP servers and tools into
the Private Agent tool registry.  Each plugin subclasses
:class:`MCPConnectorPlugin` and registers itself via :func:`register_connector`.
"""

from __future__ import annotations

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


_CONNECTORS: dict[str, MCPConnectorPlugin] = {}


def register_connector(plugin: MCPConnectorPlugin) -> None:
    """Register an external MCP connector plugin by name."""
    _CONNECTORS[plugin.name] = plugin


def get_connector(name: str) -> MCPConnectorPlugin | None:
    """Look up a registered connector plugin by name."""
    return _CONNECTORS.get(name)


def list_connectors() -> list[str]:
    """Return the names of all registered connector plugins."""
    return list(_CONNECTORS)


__all__ = [
    "MCPConnectorPlugin",
    "register_connector",
    "get_connector",
    "list_connectors",
]
