"""Kanban board data models — task cards and the board itself.

File-system driven, four lanes (todo / doing / blocked / done), cards are
markdown files with YAML frontmatter, organized by date.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any, Optional


# ── card status ──────────────────────────────────────────────

class LaneStatus:
    TODO = "todo"
    DOING = "doing"
    BLOCKED = "blocked"
    DONE = "done"

    ALL = {TODO, DOING, BLOCKED, DONE}


# ── card model ───────────────────────────────────────────────

def slugify_work_item(work_item: str) -> str:
    """Normalize a work_item to the canonical filename slug.

    ``KanbanCard.filename``, ``_write_card``'s dedup glob, and
    ``_move_card``'s source-file glob must all use this exact slug; if they
    diverge, a move cannot find the file it wrote and leaves the source card
    behind (duplicate).
    """
    slug = work_item.replace("\n", " ").replace("\r", " ").replace("\t", " ")
    for ch in '\\/*?:"<>|':
        slug = slug.replace(ch, "-")
    slug = slug.replace("  ", " ").replace("--", "-")
    slug = "".join(c for c in slug if c.isprintable())
    slug = slug.strip().lower()[:60]
    return slug or "untitled-task"


@dataclass
class KanbanCard:
    """A single kanban card.

    Filename convention: YYYYMMDD-HHMMSS__agent-id__task-slug__status.md
    """

    # core
    timestamp: str = ""  # ISO timestamp
    agent: str = ""  # agent identifier
    work_item: str = ""  # short task slug
    purpose: str = ""  # task purpose
    status: str = LaneStatus.TODO  # todo | doing | blocked | done

    # time tracking
    started_at: str = ""
    updated_at: str = ""
    completed_at: str = ""

    # content
    outcome: str = ""  # completion summary
    priority: str = "medium"  # low | medium | high
    shared_memory_link: str = ""  # link to a memory file if any
    delegated_agents: list[str] = field(default_factory=list)
    delegation_used: bool = False
    files_touched: list[str] = field(default_factory=list)

    # optional
    tags: list[str] = field(default_factory=list)
    risk_level: str = ""  # low | medium | high
    estimate_hours: float = 0.0

    def __post_init__(self):
        if not self.timestamp:
            self.timestamp = datetime.now(timezone.utc).isoformat()
        if not self.started_at:
            self.started_at = self.timestamp
        if not self.updated_at:
            self.updated_at = self.timestamp

    @property
    def card_id(self) -> str:
        """Unique id: agent/work_item"""
        return f"{self.agent}/{self.work_item}"

    @property
    def id(self) -> str:
        """Alias for card_id."""
        return self.card_id

    def to_dict(self) -> dict:
        d = asdict(self)
        d["card_id"] = self.card_id
        d["id"] = self.card_id
        return d

    @property
    def date_str(self) -> str:
        """Date string YYYY-MM-DD derived from the timestamp."""
        try:
            dt = datetime.fromisoformat(self.timestamp)
            return dt.strftime("%Y-%m-%d")
        except (ValueError, TypeError):
            return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    @property
    def filename(self) -> str:
        """Generate the card filename."""
        try:
            dt = datetime.fromisoformat(self.started_at)
            ts = dt.strftime("%Y%m%d-%H%M%S")
        except (ValueError, TypeError):
            ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        return f"{ts}__{self.agent}__{slugify_work_item(self.work_item)}__{self.status}.md"


# ── lane / board ─────────────────────────────────────────────

@dataclass
class KanbanLane:
    """A single lane."""

    status: str  # LaneStatus
    cards: list[KanbanCard] = field(default_factory=list)
    limit: int = 0  # WIP limit (0 = unlimited)

    def add_card(self, card: KanbanCard) -> None:
        card.status = self.status
        self.cards.append(card)

    def count(self) -> int:
        return len(self.cards)

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "cards": [c.to_dict() for c in self.cards],
            "limit": self.limit,
            "count": self.count(),
        }


@dataclass
class KanbanBoard:
    """The full board — four lanes."""

    name: str = "default"
    lanes: dict[str, KanbanLane] = field(default_factory=dict)
    last_updated: str = ""

    def __post_init__(self):
        if not self.lanes:
            for status in [LaneStatus.TODO, LaneStatus.DOING, LaneStatus.BLOCKED, LaneStatus.DONE]:
                self.lanes[status] = KanbanLane(status=status)
        if not self.last_updated:
            self.last_updated = datetime.now(timezone.utc).isoformat()

    def add_card(self, card: KanbanCard) -> None:
        """Add a card to its lane, deduping by agent/work_item."""
        lane = self.lanes[card.status]
        for existing in lane.cards:
            if existing.work_item == card.work_item and existing.agent == card.agent:
                existing.outcome = card.outcome
                existing.updated_at = datetime.now(timezone.utc).isoformat()
                return
        lane.add_card(card)
        self.last_updated = datetime.now(timezone.utc).isoformat()

    def move_card(self, agent: str, work_item: str, to_status: str) -> Optional[KanbanCard]:
        """Move a card between lanes."""
        card = self._find_card(agent, work_item)
        if card is None:
            return None

        old_lane = self.lanes[card.status]
        old_lane.cards.remove(card)

        card.status = to_status
        card.updated_at = datetime.now(timezone.utc).isoformat()
        if to_status == LaneStatus.DONE:
            card.completed_at = datetime.now(timezone.utc).isoformat()

        new_lane = self.lanes[to_status]
        new_lane.add_card(card)
        self.last_updated = datetime.now(timezone.utc).isoformat()
        return card

    def get_doing_cards(self) -> list[KanbanCard]:
        return list(self.lanes[LaneStatus.DOING].cards)

    def get_blocked_cards(self) -> list[KanbanCard]:
        return list(self.lanes[LaneStatus.BLOCKED].cards)

    def get_today_cards(self) -> list[KanbanCard]:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        cards = []
        for lane in self.lanes.values():
            for card in lane.cards:
                if card.date_str == today:
                    cards.append(card)
        return cards

    def stats(self) -> dict:
        """Board statistics."""
        return {
            "name": self.name,
            "todo": self.lanes[LaneStatus.TODO].count(),
            "doing": self.lanes[LaneStatus.DOING].count(),
            "blocked": self.lanes[LaneStatus.BLOCKED].count(),
            "done": self.lanes[LaneStatus.DONE].count(),
            "total": sum(l.count() for l in self.lanes.values()),
            "last_updated": self.last_updated,
        }

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "lanes": {k: v.to_dict() for k, v in self.lanes.items()},
            "last_updated": self.last_updated,
        }

    def _find_card(self, agent: str, work_item: str) -> Optional[KanbanCard]:
        for lane in self.lanes.values():
            for card in lane.cards:
                if card.agent == agent and card.work_item == work_item:
                    return card
        return None
