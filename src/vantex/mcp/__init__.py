"""Optional local MCP server for agents (read-only, redacted, stdlib-only)."""

from vantex.mcp.server import (
    PROTOCOL,
    TOOL_DEFINITIONS,
    MCPProtocolError,
    MCPServer,
    main,
)

__all__ = [
    "PROTOCOL",
    "TOOL_DEFINITIONS",
    "MCPProtocolError",
    "MCPServer",
    "main",
]
