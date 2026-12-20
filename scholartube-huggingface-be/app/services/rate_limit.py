"""Sliding-window rate limits stored in the database, so they hold across workers.

`consume` records the request first and counts afterwards. Because every request counts its own row
plus every row committed before it, at most `limit` concurrent requests can pass, even when many
arrive at the same moment (a count-then-insert check would let all of them through).
"""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models.video import RateLimitEvent

RETENTION = timedelta(days=1)
# Old rows are cleaned up on about one insert in this many, not on every request.
CLEANUP_EVERY = 50


def count_events(db: Session, *, bucket: str, key: str, window: timedelta) -> int:
    since = datetime.now(UTC) - window
    return int(
        db.scalar(
            select(func.count(RateLimitEvent.id)).where(
                RateLimitEvent.bucket == bucket,
                RateLimitEvent.key == key,
                RateLimitEvent.created_at >= since,
            )
        )
        or 0
    )


def record_event(db: Session, *, bucket: str, key: str) -> str:
    """Insert one counted event and commit it. Returns its id."""
    now = datetime.now(UTC)
    if random.randrange(CLEANUP_EVERY) == 0:
        db.execute(delete(RateLimitEvent).where(RateLimitEvent.created_at < now - RETENTION))
    event = RateLimitEvent(bucket=bucket, key=key, created_at=now)
    db.add(event)
    db.commit()
    return event.id


def ensure_allowed(db: Session, *, bucket: str, key: str, limit: int, window: timedelta, message: str) -> None:
    """Refuse when the limit is already used up (does not count this request)."""
    if count_events(db, bucket=bucket, key=key, window=window) >= limit:
        raise _too_many(db, bucket=bucket, key=key, window=window, message=message)


def consume(db: Session, *, bucket: str, key: str, limit: int, window: timedelta, message: str) -> str:
    """Count this request and refuse it when it goes over the limit. Returns the event id."""
    event_id = record_event(db, bucket=bucket, key=key)
    if count_events(db, bucket=bucket, key=key, window=window) > limit:
        release(db, event_id)
        raise _too_many(db, bucket=bucket, key=key, window=window, message=message)
    return event_id


def release(db: Session, event_id: str | None) -> None:
    """Give a counted request back, e.g. when the work it paid for failed."""
    if not event_id:
        return
    db.execute(delete(RateLimitEvent).where(RateLimitEvent.id == event_id))
    db.commit()


def _too_many(db: Session, *, bucket: str, key: str, window: timedelta, message: str) -> HTTPException:
    now = datetime.now(UTC)
    oldest = db.scalar(
        select(func.min(RateLimitEvent.created_at)).where(
            RateLimitEvent.bucket == bucket,
            RateLimitEvent.key == key,
            RateLimitEvent.created_at >= now - window,
        )
    )
    retry_after = int(window.total_seconds())
    if oldest is not None:
        if oldest.tzinfo is None:  # SQLite returns naive datetimes
            oldest = oldest.replace(tzinfo=UTC)
        retry_after = max(1, int((oldest + window - now).total_seconds()) + 1)
    return HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=message, headers={"Retry-After": str(retry_after)})
