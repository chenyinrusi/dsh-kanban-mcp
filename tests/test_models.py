"""Tests for the kanban data models."""

from __future__ import annotations

from kanban_mcp import KanbanBoard, KanbanCard, LaneStatus


def test_card_model_serializes():
    card = KanbanCard(
        agent="coder",
        work_item="test-task",
        purpose="Test",
        status=LaneStatus.DOING,
    )
    assert card.status == LaneStatus.DOING
    assert card.date_str != ""
    assert card.filename.endswith(".md")
    assert card.card_id == "coder/test-task"

    d = card.to_dict()
    assert d["agent"] == "coder"
    assert d["id"] == "coder/test-task"


def test_card_filename_sanitizes_slug():
    card = KanbanCard(agent="a", work_item='weird/name with "quotes"', status=LaneStatus.TODO)
    fn = card.filename
    assert fn.endswith("__todo.md")
    assert "/" not in fn
    assert '"' not in fn


def test_board_add_and_move_card():
    board = KanbanBoard(name="test-board")
    card = KanbanCard(agent="a", work_item="move-me", status=LaneStatus.TODO)
    board.add_card(card)

    assert board.lanes[LaneStatus.TODO].count() == 1

    moved = board.move_card("a", "move-me", LaneStatus.DONE)
    assert moved is not None
    assert moved.status == LaneStatus.DONE
    assert board.lanes[LaneStatus.TODO].count() == 0
    assert board.lanes[LaneStatus.DONE].count() == 1


def test_board_stats():
    board = KanbanBoard()
    board.add_card(KanbanCard(agent="a", work_item="t1", status=LaneStatus.DOING))
    board.add_card(KanbanCard(agent="b", work_item="t2", status=LaneStatus.DONE))
    stats = board.stats()
    assert stats["doing"] == 1
    assert stats["done"] == 1
    assert stats["total"] == 2


def test_board_dedupes_same_agent_work_item():
    board = KanbanBoard()
    board.add_card(KanbanCard(agent="a", work_item="t", status=LaneStatus.TODO))
    board.add_card(KanbanCard(agent="a", work_item="t", status=LaneStatus.TODO))
    assert board.lanes[LaneStatus.TODO].count() == 1
