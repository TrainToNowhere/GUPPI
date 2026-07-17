"""Weekly cleanup (M5): conservative AI suggestions, confirmed one by one.

The model only ever proposes; nothing is archived without the user pressing the
button (plan §2 Phase 3). Suggestions are checked against the candidate list
afterwards — a hallucinated or already-archived id is dropped rather than shown
(lesson learned #6: rather suggest nothing than something wrong).
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select

from workplanner.db.engine import session
from workplanner.db.models import Item
from workplanner.llm import prompts
from workplanner.llm.client import LlmClient
from workplanner.llm.schemas import CleanupSuggestions
from workplanner.services import items as items_service
from workplanner.services import settings

CANDIDATE_LIMIT = 60
CLEANUP_INTERVAL_DAYS = 7


def candidates(now: datetime | None = None, limit: int = CANDIDATE_LIMIT) -> list[Item]:
    """Active entries worth reviewing: done ones, and everything untouched for a week."""
    now = now or datetime.now()
    cutoff = now - timedelta(days=7)
    with session() as s:
        return list(
            s.scalars(
                select(Item)
                .where(Item.archived_at.is_(None), Item.updated_at <= cutoff)
                .order_by(Item.created_at)
                .limit(limit)
            ).all()
        )


def _format_candidates(items: list[Item]) -> str:
    lines = []
    for item in items:
        parts = [f"id={item.id}", f"type={item.type.value}", f'title="{item.title}"']
        if item.notes:
            parts.append(f'notes="{item.notes[:120]}"')
        if item.category:
            parts.append(f"category={item.category}")
        if item.due_at is not None:
            parts.append(f"due={prompts.format_date(item.due_at)}")
        parts.append("done" if item.done else "open")
        parts.append(f"created={prompts.format_date(item.created_at)}")
        lines.append(" | ".join(parts))
    return "\n".join(lines)


def suggest(client: LlmClient, now: datetime | None = None) -> list[dict]:
    """Ask the quality model which candidates can go. Returns [] when there is nothing to do."""
    now = now or datetime.now()
    items = candidates(now)
    if not items:
        return []
    model = settings.get("model_quality") or settings.get("model_standard") or "qwen3:8b"
    result = client.structured(
        "cleanup",
        prompts.load("cleanup"),
        f"{prompts.current_date_line(now)}\n\nCandidates:\n{_format_candidates(items)}",
        CleanupSuggestions,
        model,
    )
    by_id = {item.id: item for item in items}
    return [
        {
            "item_id": suggestion.item_id,
            "kind": suggestion.kind,
            "reason": suggestion.reason,
            "title": by_id[suggestion.item_id].title,
        }
        for suggestion in result.suggestions
        if suggestion.item_id in by_id
    ]


def accept(item_id: int) -> None:
    items_service.archive(item_id)


def mark_run(now: datetime | None = None) -> None:
    settings.set("cleanup_last_date", (now or datetime.now()).date().isoformat())


def is_due(now: datetime | None = None) -> bool:
    """True once a week — used to nudge the user, never to archive on its own."""
    now = now or datetime.now()
    last = settings.get("cleanup_last_date")
    if not last:
        return True
    try:
        last_date = datetime.fromisoformat(last).date()
    except ValueError:
        return True
    return (now.date() - last_date).days >= CLEANUP_INTERVAL_DAYS
