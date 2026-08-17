# backend/app/services/opportunity_upsert.py
"""Single atomic upsert path for `opportunities`.

Every opportunity write (Grants.gov, SAM.gov, AI research agent) goes through
`upsert_opportunity`, which:
  * normalizes `source_url` so the unique key is canonical (Global Constraint),
  * computes the description embedding used by the matching pre-filter,
  * performs a real `INSERT ... ON CONFLICT (source_url) DO UPDATE`, so
    concurrent runs cannot race a check-then-insert into an IntegrityError.
"""
import uuid
from sqlalchemy import literal_column
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.opportunity import Opportunity
from app.services.dedup import normalize_url
from app.services.matching import embed_text

# Columns that must never be overwritten by a conflicting insert.
_INSERT_ONLY = {"id", "source_url", "created_at"}


def build_embedding(title: str | None, description: str | None) -> list[float]:
    """Embedding text for an opportunity: title plus description."""
    return embed_text(f"{title or ''} {description or ''}".strip())


async def upsert_opportunity(
    session: AsyncSession,
    source_url: str,
    fields: dict,
) -> tuple[uuid.UUID, bool]:
    """Atomically insert-or-update one opportunity.

    Returns `(opportunity_id, created)` where `created` is True when this call
    inserted a new row (Postgres reports this via `xmax = 0` on the returned
    tuple), so callers can keep their "new opportunities" counts accurate.
    """
    url = normalize_url(source_url)

    values = {key: value for key, value in fields.items() if key not in _INSERT_ONLY}
    values.setdefault(
        "description_embedding",
        build_embedding(values.get("title"), values.get("description")),
    )

    update_values = dict(values)
    values["source_url"] = url
    values["id"] = uuid.uuid4()

    stmt = (
        pg_insert(Opportunity)
        .values(**values)
        .on_conflict_do_update(index_elements=["source_url"], set_=update_values)
        .returning(Opportunity.id, literal_column("(xmax = 0)").label("created"))
    )

    row = (await session.execute(stmt)).first()
    if row is None:  # pragma: no cover - ON CONFLICT DO UPDATE always returns a row
        return values["id"], False
    return row[0], bool(row[1])
