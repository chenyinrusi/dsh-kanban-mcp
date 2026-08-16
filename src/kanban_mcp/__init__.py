"""dsh-kanban-mcp — filesystem-driven four-lane kanban board as an MCP server.

A kanban board is just a directory tree with markdown cards::

    <base_dir>/YYYY/YYYY-MM/YYYY-MM-DD/{todo,doing,blocked,done}/YYYYMMDD-HHMMSS__agent__slug__status.md

The board survives restarts, is diffable in git, and needs no database. The
``KanbanManager`` exposes full CRUD for library users; the MCP server exposes
the read-only query surface (board / status / doing / blocked / done-today).
"""

from __future__ import annotations

__version__ = "0.1.1"

from .models import KanbanBoard, KanbanCard, KanbanLane, LaneStatus
from .board import KanbanManager
from .mcp_server import KanbanMcpServer

__all__ = [
    "KanbanManager",
    "KanbanCard",
    "KanbanLane",
    "KanbanBoard",
    "LaneStatus",
    "KanbanMcpServer",
    "__version__",
]
