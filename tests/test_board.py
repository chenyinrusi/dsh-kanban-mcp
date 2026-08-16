"""Tests for the filesystem-driven KanbanManager."""

from __future__ import annotations

import pytest

from kanban_mcp import KanbanManager, LaneStatus


@pytest.fixture
def kanban(tmp_path):
    return KanbanManager(base_dir=str(tmp_path / "kanban"))


def test_create_doing_card(kanban):
    card = kanban.create_doing_card(
        agent="coder",
        work_item="build-api",
        purpose="Build REST API",
    )
    assert card.status == LaneStatus.DOING
    assert card.agent == "coder"
    assert card.work_item == "build-api"


def test_create_card_with_details(kanban):
    card = kanban.create_card(
        agent="analyst",
        work_item="analyze-data",
        purpose="Analyze sales data",
        status=LaneStatus.TODO,
        priority="high",
        shared_memory_link=".agent/shared_memory/active/task_shared.md",
        delegated_agents=["sql-tuner", "viz-engineer"],
        files_touched=["data/sales.csv", "reports/sales.md"],
    )
    assert card.status == LaneStatus.TODO
    assert card.priority == "high"
    assert "sql-tuner" in card.delegated_agents


def test_move_to_done(kanban):
    kanban.create_doing_card("coder", "task-x", "Test task")
    card = kanban.move_to_done("coder", "task-x", "Completed successfully")

    assert card is not None
    assert card.status == LaneStatus.DONE
    assert card.completed_at != ""
    assert "Completed" in card.outcome

    # the source lane must be empty after the move — the card must not
    # exist in both lanes (regression: _move_card used a different path
    # layout than _write_card, so the source file was never removed)
    board = kanban.get_board()
    assert board.lanes[LaneStatus.DOING].count() == 0
    assert any(c.work_item == "task-x" for c in board.lanes[LaneStatus.DONE].cards)
    # a moved card is one card, not two
    assert board.stats()["total"] == 1


def test_move_to_blocked(kanban):
    kanban.create_doing_card("coder", "blocked-task", "Something is blocking")
    card = kanban.move_to_blocked("coder", "blocked-task", "Waiting for API key")

    assert card is not None
    assert card.status == LaneStatus.BLOCKED
    assert "API key" in card.outcome

    # source lane empty after the move (same regression as move_to_done)
    board = kanban.get_board()
    assert board.lanes[LaneStatus.DOING].count() == 0
    assert any(c.work_item == "blocked-task" for c in board.lanes[LaneStatus.BLOCKED].cards)
    assert board.stats()["total"] == 1


@pytest.mark.parametrize(
    "work_item",
    ["build-api", "Build API", "build api", "build/api:v2", "BuildAPI"],
)
def test_move_removes_source_for_any_slug(kanban, work_item):
    """A move must remove the source card for every slug, not just ones with
    no spaces or special characters (regression: _move_card used a different
    slug normalization than _write_card / KanbanCard.filename)."""
    kanban.create_doing_card("coder", work_item, "Task")
    kanban.move_to_done("coder", work_item, "Done")

    board = kanban.get_board()
    assert board.lanes[LaneStatus.DOING].count() == 0
    assert board.stats()["total"] == 1


def test_update_card(kanban):
    card = kanban.create_doing_card("coder", "update-me", "Update this")
    updated = kanban.update_card(card, outcome="Step 1 completed")

    assert updated.outcome == "Step 1 completed"
    assert updated.updated_at != card.started_at


def test_find_card(kanban):
    kanban.create_doing_card("agent-a", "find-me", "Find this card")
    card = kanban.find_card("agent-a", "find-me")
    assert card is not None
    assert card.agent == "agent-a"


def test_get_board(kanban):
    kanban.create_card("a", "t1", "Task 1", status=LaneStatus.TODO)
    kanban.create_card("b", "t2", "Task 2", status=LaneStatus.DOING)
    kanban.create_card("c", "t3", "Task 3", status=LaneStatus.DONE)

    board = kanban.get_board()
    assert board.lanes[LaneStatus.TODO].count() >= 1
    assert board.lanes[LaneStatus.DOING].count() >= 1
    assert board.lanes[LaneStatus.DONE].count() >= 1


def test_stats(kanban):
    kanban.create_card("a", "t1", "T", status=LaneStatus.DOING)
    kanban.create_card("b", "t2", "T", status=LaneStatus.DONE)

    stats = kanban.stats()
    assert stats["doing"] >= 1
    assert stats["done"] >= 1
    assert stats["total"] >= 2


def test_no_duplicate_cards(kanban):
    kanban.create_doing_card("coder", "no-dup", "First")
    kanban.create_doing_card("coder", "no-dup", "Second")

    cards = kanban.get_doing_cards()
    coder_cards = [c for c in cards if c.agent == "coder" and c.work_item == "no-dup"]
    assert len(coder_cards) == 1


def test_board_survives_reload(kanban):
    """The board is filesystem-driven: a fresh manager sees the same cards."""
    kanban.create_doing_card("coder", "persist-me", "Persist across reloads")

    reloaded = KanbanManager(base_dir=kanban.base_path)
    board = reloaded.get_board()
    assert board.lanes[LaneStatus.DOING].count() >= 1
    assert any(c.work_item == "persist-me" for c in board.lanes[LaneStatus.DOING].cards)


def test_atomic_write_no_partial_file(kanban):
    """Card files must be complete (never half-written) — atomic write path."""
    kanban.create_doing_card("coder", "atomic", "Write atomically")
    files = list(kanban.base_path.rglob("*.md"))
    assert len(files) == 1
    text = files[0].read_text(encoding="utf-8")
    assert text.startswith("---")
    assert "## Work summary" in text
