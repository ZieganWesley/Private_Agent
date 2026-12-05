"""MCP tools: configured server validation, isolation, and tool discovery."""

import shutil  # noqa: F401  (re-exported for test patching)
import tempfile  # noqa: F401  (re-exported for test patching)

from ui.console import console  # noqa: F401  (re-exported for test patching)

_mcp_sandbox_dirs: list[str] = []

from ..network import (  # noqa: E402
    mcp_http_client_factory,
    validate_explicit_service_url,
)
from .mcp_tools import (  # noqa: E402
    _remove_mcp_sandbox_dir,
    close_mcp_sandbox_dirs,
    load_configured_mcp_tools,
)

__all__ = [
    "close_mcp_sandbox_dirs",
    "console",
    "load_configured_mcp_tools",
    "mcp_http_client_factory",
    "shutil",
    "tempfile",
    "validate_explicit_service_url",
    "_mcp_sandbox_dirs",
    "_remove_mcp_sandbox_dir",
]
