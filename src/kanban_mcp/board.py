"""Kanban board manager — filesystem-driven board operations.

Layout::

    kanban/YYYY/YYYY-MM/YYYY-MM-DD/{todo,doing,blocked,done}/
    YYYYMMDD-HHMMSS__agent-id__task-slug__status.md   (YAML frontmatter + markdown)

Everything is plain files, so the board is git-diffable, survives restarts, and
needs no database. Writes go through an atomic temp-file + ``os.replace`` so a
concurrent reader never sees a half-written card.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from ._atomic import atomic_write_text
from .models import KanbanCard, KanbanBoard, KanbanLane, LaneStatus

logger = logging.getLogger(__name__)

# ── constants ──────────────────────────────────────────────────

DEFAULT_KANBAN_DIR = ".agent/kanban"
CARD_TEMPLATE = """---
timestamp: {timestamp}
started_at: {started_at}
updated_at: {updated_at}
completed_at: {completed_at}
agent: {agent}
work_item: {work_item}
purpose: {purpose}
outcome: {outcome}
status: {status}
priority: {priority}
shared_memory_link: {shared_memory_link}
delegated_agents:{delegated_agents}
delegation_used: {delegation_used}
files_touched:{files_touched}
---

## Work summary
{work_summary}

## Risks or blockers
{risks}

## Next step
{next_step}
"""


class KanbanManager:
    """Filesystem-driven kanban board manager.

    Usage::

        kanban = KanbanManager(base_dir="kanban")

        # start a task
        card = kanban.create_doing_card(
            agent="coder",
            work_item="build-api-endpoint",
            purpose="Build REST API endpoint for user service",
        )

        # update progress
        kanban.update_card(card, outcome="Implemented GET /users/{id}")

        # finish
        kanban.move_to_done("coder", "build-api-endpoint", "API endpoint complete")
    """

    def __init__(self, base_dir: str = DEFAULT_KANBAN_DIR):
        self.base_path = Path(base_dir)
        self.base_path.mkdir(parents=True, exist_ok=True)
        logger.info("KanbanManager initialized: %s", self.base_path)

    # ── card CRUD ─────────────────────────────────────────

    def create_card(
        self,
        agent: str,
        work_item: str,
        purpose: str,
        status: str = LaneStatus.DOING,
        priority: str = "medium",
        shared_memory_link: str = "",
        delegated_agents: Optional[list[str]] = None,
        delegation_used: bool = False,
        files_touched: Optional[list[str]] = None,
        outcome: str = "",
        work_summary: str = "",
        risks: str = "None",
        next_step: str = "Continue task execution.",
    ) -> KanbanCard:
        """Create a new card and write it to disk."""
        now = datetime.now(timezone.utc)

        card = KanbanCard(
            timestamp=now.isoformat(),
            agent=agent,
            work_item=work_item,
            purpose=purpose,
            status=status,
            priority=priority,
            shared_memory_link=shared_memory_link,
            delegated_agents=delegated_agents or [],
            delegation_used=delegation_used,
            files_touched=files_touched or ["<path>"],
            outcome=outcome or ("In progress" if status == LaneStatus.DOING else ""),
            started_at=now.isoformat(),
            updated_at=now.isoformat(),
        )

        self._write_card(card, work_summary, risks, next_step)
        logger.info("Kanban card created: %s/%s [%s]", card.agent, card.work_item, card.status)
        return card

    def create_doing_card(
        self,
        agent: str,
        work_item: str,
        purpose: str,
        **kwargs,
    ) -> KanbanCard:
        """Create a card in the doing lane (common shortcut)."""
        return self.create_card(
            agent=agent,
            work_item=work_item,
            purpose=purpose,
            status=LaneStatus.DOING,
            **kwargs,
        )

    def update_card(
        self,
        card: KanbanCard,
        outcome: Optional[str] = None,
        risk_level: Optional[str] = None,
        files_touched: Optional[list[str]] = None,
    ) -> KanbanCard:
        """Update a card's content and rewrite its file."""
        card.updated_at = datetime.now(timezone.utc).isoformat()
        if outcome is not None:
            card.outcome = outcome
        if risk_level is not None:
            card.risk_level = risk_level
        if files_touched is not None:
            card.files_touched = files_touched

        self._write_card(card)
        logger.debug("Kanban card updated: %s/%s", card.agent, card.work_item)
        return card

    def move_to_done(
        self,
        agent: str,
        work_item: str,
        outcome: str,
    ) -> Optional[KanbanCard]:
        """Move a doing card to the done lane."""
        return self._move_card(agent, work_item, LaneStatus.DONE, outcome)

    def move_to_blocked(
        self,
        agent: str,
        work_item: str,
        reason: str,
    ) -> Optional[KanbanCard]:
        """Move a card to the blocked lane."""
        return self._move_card(agent, work_item, LaneStatus.BLOCKED, reason)

    def update_doing(self, agent: str, work_item: str, outcome: str) -> Optional[KanbanCard]:
        """Update a doing card's outcome."""
        card = self._find_active_card(agent, work_item)
        if card:
            return self.update_card(card, outcome=outcome)
        return None

    # ── queries ──────────────────────────────────────────────

    def get_board(self) -> KanbanBoard:
        """Load the full board."""
        board = KanbanBoard()

        for status in LaneStatus.ALL:
            cards = self._scan_status(status)
            for card in cards:
                board.lanes[status].add_card(card)

        return board

    def get_today_board(self) -> KanbanBoard:
        """Load today's board."""
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        board = KanbanBoard()

        for status in LaneStatus.ALL:
            cards = self._scan_status(status)
            for card in cards:
                if card.date_str == today:
                    board.lanes[status].add_card(card)

        return board

    def get_doing_cards(self) -> list[KanbanCard]:
        return self._scan_status(LaneStatus.DOING)

    def get_blocked_cards(self) -> list[KanbanCard]:
        return self._scan_status(LaneStatus.BLOCKED)

    def get_done_today(self) -> list[KanbanCard]:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        cards = self._scan_status(LaneStatus.DONE)
        return [c for c in cards if c.date_str == today]

    def find_card(self, agent: str, work_item: str) -> Optional[KanbanCard]:
        return self._find_active_card(agent, work_item)

    def stats(self) -> dict:
        board = self.get_board()
        return board.stats()

    # ── internals ────────────────────────────────────────────

    def _write_card(
        self,
        card: KanbanCard,
        work_summary: str = "",
        risks: str = "None",
        next_step: str = "",
    ) -> None:
        """Write a card to the filesystem.

        Layout matches the documented ``YYYY/YYYY-MM/YYYY-MM-DD/<status>/``
        hierarchy (see module docstring) so ``_move_card`` can find and remove
        the source file after moving.
        """
        date_parts = card.date_str.split("-")
        if len(date_parts) == 3:
            year = date_parts[0]
            month = f"{date_parts[0]}-{date_parts[1]}"
            day = card.date_str
        else:
            now = datetime.now(timezone.utc)
            year = now.strftime("%Y")
            month = now.strftime("%Y-%m")
            day = now.strftime("%Y-%m-%d")

        lane_dir = self.base_path / year / month / day / card.status
        lane_dir.mkdir(parents=True, exist_ok=True)

        # remove old files for the same work_item (avoid duplicates)
        safe_agent = card.agent.replace("\n", " ").replace("\r", " ")
        safe_work = card.work_item
        safe_work = safe_work.replace("\n", " ").replace("\r", " ").replace("\t", " ")
        for ch in '\\/*?:"<>|':
            safe_work = safe_work.replace(ch, "-")
        safe_work = safe_work.replace("  ", " ").replace("--", "-").strip().lower()[:60]
        safe_work = "".join(c for c in safe_work if c.isprintable())
        if not safe_work.strip():
            safe_work = "untitled-task"
        for old_file in lane_dir.glob(f"*__{safe_agent}__{safe_work}__{card.status}.md"):
            old_file.unlink()

        # write the new file atomically
        filepath = lane_dir / card.filename
        atomic_write_text(
            filepath,
            CARD_TEMPLATE.format(
                timestamp=card.timestamp,
                started_at=card.started_at,
                updated_at=card.updated_at,
                completed_at=card.completed_at,
                agent=card.agent,
                work_item=card.work_item,
                purpose=card.purpose,
                outcome=card.outcome,
                status=card.status,
                priority=card.priority,
                shared_memory_link=card.shared_memory_link,
                delegated_agents=(
                    "\n  - " + "\n  - ".join(card.delegated_agents)
                    if card.delegated_agents
                    else ""
                ),
                delegation_used=str(card.delegation_used).lower(),
                files_touched=(
                    "\n  - " + "\n  - ".join(card.files_touched)
                    if card.files_touched
                    else "\n  - <path>"
                ),
                work_summary=work_summary or "- In progress",
                risks=risks,
                next_step=next_step or f"- Continue task: {card.work_item}",
            ),
        )

    def _move_card(
        self,
        agent: str,
        work_item: str,
        to_status: str,
        outcome: str = "",
    ) -> Optional[KanbanCard]:
        """Move a card between lanes."""
        card = self._find_active_card(agent, work_item)
        if card is None:
            logger.warning("Card not found: %s/%s", agent, work_item)
            return None

        old_status = card.status
        card.status = to_status
        card.updated_at = datetime.now(timezone.utc).isoformat()
        card.outcome = outcome

        if to_status == LaneStatus.DONE:
            card.completed_at = datetime.now(timezone.utc).isoformat()

        # write to the new location
        self._write_card(card)

        # remove the old file (if it exists and the path differs)
        date_parts = card.date_str.split("-")
        old_dir = self.base_path / date_parts[0] / f"{date_parts[0]}-{date_parts[1]}" / card.date_str / old_status

        slug = card.work_item.replace(" ", "-")[:50]
        for old_file in old_dir.glob(f"*__{card.agent}__{slug}__{old_status}.md"):
            try:
                old_file.unlink()
            except OSError:
                pass

        logger.info(
            "Kanban card moved: %s/%s [%s → %s]",
            card.agent, card.work_item, old_status, to_status,
        )
        return card

    def _find_active_card(self, agent: str, work_item: str) -> Optional[KanbanCard]:
        """Search all lanes for a card."""
        slug = work_item.replace(" ", "-")[:50]
        for status in LaneStatus.ALL:
            cards = self._scan_status(status)
            for card in cards:
                if card.agent == agent and card.work_item == work_item:
                    return card
                # also match by filename slug
                if card.agent == agent and slug in card.work_item.replace(" ", "-"):
                    return card
        return None

    def _scan_status(self, status: str, max_days_back: int = 30) -> list[KanbanCard]:
        """Scan cards for the given status."""
        cards = []
        pattern = f"*__*__*__{status}.md"

        for filepath in self.base_path.rglob(pattern):
            try:
                card = self._parse_card_file(filepath)
                if card:
                    cards.append(card)
            except Exception as exc:  # noqa: BLE001 - one bad card must not kill the scan
                logger.debug("Failed to parse card: %s — %s", filepath, exc)

        return cards

    def _parse_card_file(self, filepath: Path) -> Optional[KanbanCard]:
        """Parse a KanbanCard from a markdown file."""
        try:
            text = filepath.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return None

        # parse YAML frontmatter (simple key: value lines)
        fm: dict[str, str] = {}
        if text.startswith("---"):
            end_idx = text.find("---", 3)
            if end_idx > 0:
                fm_text = text[4:end_idx]
                for line in fm_text.split("\n"):
                    line = line.strip()
                    if ":" in line and not line.startswith("  - "):
                        key, value = line.split(":", 1)
                        fm[key.strip()] = value.strip()

        return KanbanCard(
            timestamp=str(fm.get("timestamp", "")),
            agent=str(fm.get("agent", "")),
            work_item=str(fm.get("work_item", "")),
            purpose=str(fm.get("purpose", "")),
            status=str(fm.get("status", LaneStatus.TODO)),
            started_at=str(fm.get("started_at", "")),
            updated_at=str(fm.get("updated_at", "")),
            completed_at=str(fm.get("completed_at", "")),
            outcome=str(fm.get("outcome", "")),
            priority=str(fm.get("priority", "medium")),
            shared_memory_link=str(fm.get("shared_memory_link", "")),
        )
