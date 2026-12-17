"""Pure search helpers and shared persistence for personal document lists."""
from datetime import datetime, timezone
from typing import Iterable

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from editor_models import PageVisit, FileActivity, now


def words(query: str) -> tuple[str, ...]:
    """Literal case-insensitive terms (including Cyrillic); no SQL wildcards."""
    return tuple(dict.fromkeys(query.casefold().split()))


def text_values(value):
    """Extract JSON values, not technical property names."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from text_values(item)
    elif isinstance(value, list):
        for item in value:
            yield from text_values(item)
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        yield str(value)


def find_matches(fields: Iterable[tuple[str, str, dict]], terms: tuple[str, ...]):
    """All query terms must occur in a document; return every matching line.
    A line can match one term while another line matches the other term.
    """
    if not terms:
        return []
    seen = set()
    matches = []
    for field, text, location in fields:
        for number, line in enumerate(text.splitlines() or [text], 1):
            folded = line.casefold()
            found = {term for term in terms if term in folded}
            if found:
                seen.update(found)
                matches.append({'field': field, 'line': number, 'text': line, **location})
    return matches if seen == set(terms) else []


def utc(value: datetime | None):
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


async def upsert_activity(db, model, key, values):
    """Atomic upsert prevents duplicate visits/favorites from multiple tabs."""
    insert = pg_insert if db.get_bind().dialect.name == 'postgresql' else sqlite_insert
    stmt = insert(model).values(**key, **values)
    stmt = stmt.on_conflict_do_update(index_elements=list(key), set_=values)
    await db.execute(stmt)
    await db.commit()


async def record_page_visit(db, page_id, user_id):
    await upsert_activity(db, PageVisit, {'user_id': user_id, 'page_id': page_id}, {'opened_at': now()})


async def record_file_visit(db, file_id, user_id):
    await upsert_activity(db, FileActivity, {'user_id': user_id, 'file_id': file_id}, {'opened_at': now()})
