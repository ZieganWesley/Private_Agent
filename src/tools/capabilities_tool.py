"""Tool for escalating to an additional capability pack (Part F3)."""

from langchain_core.tools import tool


@tool
def enable_capability(name: str) -> str:
    """Enable an additional capability pack for the current turn."""
    from agent.capabilities import enable_capability as _enable

    return _enable(name)
