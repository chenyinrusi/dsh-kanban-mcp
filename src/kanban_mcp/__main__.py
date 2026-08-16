"""Allow ``python -m kanban_mcp`` to start the MCP server (stdio)."""

from __future__ import annotations

import sys

from .mcp_server import main

if __name__ == "__main__":
    sys.exit(main())
