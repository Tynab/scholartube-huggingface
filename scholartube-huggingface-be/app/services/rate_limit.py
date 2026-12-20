"""Sliding-window rate limits stored in the database, so they hold across workers."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models.video import RateLimitEvent

RETENTION = timedelta(days=1)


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


def record_event(db: Session, *, bucket: str, key: str) -> None:
    now = datetime.now(UTC)
    db.execute(delete(RateLimitEvent).where(RateLimitEvent.created_at < now - RETENTION))
    db.add(RateLimitEvent(bucket=bucket, key=key, created_at=now))
    db.commit()


def ensure_allowed(db: Session, *, bucket: str, key: str, limit: int, window: timedelta, message: str) -> None:
    if count_events(db, bucket=bucket, key=key, window=window) >= limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=message,
            headers={"Retry-After": str(int(window.total_seconds()))},
        )


def consume(db: Session, *, bucket: str, key: str, limit: int, window: timedelta, message: str) -> None:
    """Check the limit and count this request."""
    ensure_allowed(db, bucket=bucket, key=key, limit=limit, window=window, message=message)
    record_event(db, bucket=bucket, key=key)
