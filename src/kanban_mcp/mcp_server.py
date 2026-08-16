"""MCP server exposing a filesystem-driven kanban board as read-only tools.

Run with stdio transport:

    python -m kanban_mcp.mcp_server
    # or: kanban-mcp

Requires the optional dependency:  pip install "dsh-kanban-mcp[mcp]"

All MCP tools are read-only (board / status / doing / blocked / done-today).
Full card CRUD is available through the ``KanbanManager`` Python API — write
tools can be added later without breaking the read contract.

The board lives in a plain directory tree (default ``.agent/kanban``) so it
survives restarts and is git-diffable. Pass a different ``base_dir`` per tool
call to point at any board.

Tools:
    kanban_board(base_dir)       — full four-lane board with card details
    kanban_status(base_dir)      — per-lane card counts + total
    kanban_doing(base_dir)       — cards currently in progress
    kanban_blocked(base_dir)     — blocked cards
    kanban_done_today(base_dir)  — cards completed today
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from .board import KanbanManager
from .models import LaneStatus

DEFAULT_KANBAN_DIR = ".agent/kanban"


# ── protocol-neutral core (no MCP dependency) ──────────────────
class KanbanMcpServer:
    """Expose a kanban board as plain tool functions (dict in / dict out).

    The FastMCP wrapper below delegates to these handlers, and so do the
    tests — the core is testable without the MCP runtime installed.
    """

    def __init__(self, base_dir: str = DEFAULT_KANBAN_DIR):
        self.base_dir = base_dir

    def _kanban(self) -> KanbanManager:
        return KanbanManager(base_dir=self.base_dir)

    # ── kanban_board ────────────────────────────────────────────

    def board(self, _args: Optional[dict] = None) -> dict[str, Any]:
        board = self._kanban().get_board()
        lanes: dict[str, list[dict]] = {}
        for lane_name, lane in board.lanes.items():
            lanes[lane_name] = [
                {
                    "agent": card.agent,
                    "work_item": card.work_item,
                    "purpose": card.purpose,
                    "status": card.status,
                    "outcome": card.outcome,
                    "priority": card.priority,
                    "started_at": card.started_at,
                    "updated_at": card.updated_at,
                }
                for card in lane.cards
            ]
        return {
            "lanes": lanes,
            "total_cards": sum(len(l) for l in lanes.values()),
        }

    # ── kanban_status ───────────────────────────────────────────

    def status(self, _args: Optional[dict] = None) -> dict[str, Any]:
        stats = self._kanban().stats()
        return {
            "total_cards": stats.get("total", 0),
            "by_lane": {
                lane: stats.get(lane, 0)
                for lane in (LaneStatus.TODO, LaneStatus.DOING, LaneStatus.BLOCKED, LaneStatus.DONE)
            },
        }

    # ── extra read queries ──────────────────────────────────────

    def doing(self, _args: Optional[dict] = None) -> dict[str, Any]:
        cards = self._kanban().get_doing_cards()
        return {"cards": [c.to_dict() for c in cards], "count": len(cards)}

    def blocked(self, _args: Optional[dict] = None) -> dict[str, Any]:
        cards = self._kanban().get_blocked_cards()
        return {"cards": [c.to_dict() for c in cards], "count": len(cards)}

    def done_today(self, _args: Optional[dict] = None) -> dict[str, Any]:
        cards = self._kanban().get_done_today()
        return {"cards": [c.to_dict() for c in cards], "count": len(cards)}

    def execute_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        """Dispatch by tool name (compat with protocol-neutral callers)."""
        dispatch = {
            "kanban_board": self.board,
            "kanban_status": self.status,
            "kanban_doing": self.doing,
            "kanban_blocked": self.blocked,
            "kanban_done_today": self.done_today,
        }
        handler = dispatch.get(name)
        if handler is None:
            raise ValueError(f"Unknown tool: {name}")
        return handler(arguments)


# ── FastMCP wrapper (optional dependency) ───────────────────────
try:
    from fastmcp import FastMCP
except ImportError:  # pragma: no cover
    try:
        from mcp.server.fastmcp import FastMCP  # type: ignore
    except ImportError:  # pragma: no cover
        FastMCP = None  # type: ignore[assignment,misc]


def kanban_board(base_dir: str = DEFAULT_KANBAN_DIR) -> dict[str, Any]:
    """Full four-lane board (todo / doing / blocked / done) with card details."""
    return KanbanMcpServer(base_dir=base_dir).board()


def kanban_status(base_dir: str = DEFAULT_KANBAN_DIR) -> dict[str, Any]:
    """Per-lane card counts and the total."""
    return KanbanMcpServer(base_dir=base_dir).status()


def kanban_doing(base_dir: str = DEFAULT_KANBAN_DIR) -> dict[str, Any]:
    """Cards currently in the doing lane."""
    return KanbanMcpServer(base_dir=base_dir).doing()


def kanban_blocked(base_dir: str = DEFAULT_KANBAN_DIR) -> dict[str, Any]:
    """Cards currently in the blocked lane."""
    return KanbanMcpServer(base_dir=base_dir).blocked()


def kanban_done_today(base_dir: str = DEFAULT_KANBAN_DIR) -> dict[str, Any]:
    """Cards completed today."""
    return KanbanMcpServer(base_dir=base_dir).done_today()


def _build_server():
    mcp = FastMCP("dsh-kanban-mcp")
    mcp.tool()(kanban_board)
    mcp.tool()(kanban_status)
    mcp.tool()(kanban_doing)
    mcp.tool()(kanban_blocked)
    mcp.tool()(kanban_done_today)
    return mcp


def main(argv: list[str] | None = None) -> int:
    if FastMCP is None:
        raise SystemExit("fastmcp is not installed; run: pip install 'dsh-kanban-mcp[mcp]'")
    _build_server().run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
