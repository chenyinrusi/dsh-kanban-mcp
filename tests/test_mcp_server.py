"""Tests for the MCP tool handlers (importable without the MCP runtime)."""

from __future__ import annotations

from kanban_mcp import KanbanManager, LaneStatus, mcp_server


def _seed(tmp_path):
    """Seed a board in a temp dir and return its path as string."""
    base = str(tmp_path / "board")
    kanban = KanbanManager(base_dir=base)
    kanban.create_doing_card("coder", "api", "Build the API")
    kanban.create_doing_card("coder", "db", "Migrate the DB")
    kanban.create_card("qa", "test-plan", "Write test plan", status=LaneStatus.TODO)
    kanban.create_card("qa", "audit", "Audit logs", status=LaneStatus.BLOCKED)
    done = kanban.create_card("coder", "docs", "Write docs", status=LaneStatus.DONE)
    return base, done


def test_kanban_board_tool(tmp_path):
    base, _ = _seed(tmp_path)
    res = mcp_server.kanban_board(base_dir=base)
    assert res["total_cards"] == 5
    assert len(res["lanes"][LaneStatus.DOING]) == 2
    assert len(res["lanes"][LaneStatus.TODO]) == 1
    assert res["lanes"][LaneStatus.DOING][0]["agent"] == "coder"


def test_kanban_status_tool(tmp_path):
    base, _ = _seed(tmp_path)
    res = mcp_server.kanban_status(base_dir=base)
    assert res["total_cards"] == 5
    assert res["by_lane"]["doing"] == 2
    assert res["by_lane"]["blocked"] == 1
    # by_lane must contain exactly the four lanes — metadata keys such as
    # "name" / "last_updated" from stats() must not leak in (regression)
    assert set(res["by_lane"]) == set(LaneStatus.ALL)


def test_kanban_doing_and_blocked_tools(tmp_path):
    base, _ = _seed(tmp_path)
    doing = mcp_server.kanban_doing(base_dir=base)
    assert doing["count"] == 2
    blocked = mcp_server.kanban_blocked(base_dir=base)
    assert blocked["count"] == 1
    assert blocked["cards"][0]["work_item"] == "audit"


def test_kanban_done_today_tool(tmp_path):
    base, done = _seed(tmp_path)
    res = mcp_server.kanban_done_today(base_dir=base)
    # the seeded DONE card carries today's timestamp, so it should appear
    assert res["count"] >= 1
    assert any(c["work_item"] == "docs" for c in res["cards"])


def test_execute_tool_dispatch(tmp_path):
    base, _ = _seed(tmp_path)
    server = mcp_server.KanbanMcpServer(base_dir=base)
    assert server.execute_tool("kanban_board", {})["total_cards"] == 5
    assert server.execute_tool("kanban_status", {})["by_lane"]["doing"] == 2
    try:
        server.execute_tool("nope", {})
        assert False, "expected ValueError"
    except ValueError:
        pass


def test_empty_board(tmp_path):
    base = str(tmp_path / "empty")
    res = mcp_server.kanban_board(base_dir=base)
    assert res["total_cards"] == 0
    status = mcp_server.kanban_status(base_dir=base)
    assert status["total_cards"] == 0
