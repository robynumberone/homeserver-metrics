from datetime import UTC, datetime, timedelta
from enum import StrEnum

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import Sample
from app.schemas import Point, SampleIn

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


class Range(StrEnum):
    DAY = "24h"
    WEEK = "7d"
    MONTH = "30d"


# Duration and bucket size: every view has roughly 300 points, however long it is.
RANGES = {
    Range.DAY: (timedelta(hours=24), timedelta(minutes=5)),
    Range.WEEK: (timedelta(days=7), timedelta(minutes=30)),
    Range.MONTH: (timedelta(days=30), timedelta(hours=2)),
}


def save(session: Session, samples: list[SampleIn]) -> int:
    """Store samples. Existing timestamps are left untouched,
    so the collector can safely resend everything after a failure."""
    stmt = (
        insert(Sample)
        .values([s.model_dump() for s in samples])
        .on_conflict_do_nothing()
        .returning(Sample.ts)
    )
    stored = len(session.scalars(stmt).all())
    session.commit()
    return stored


def latest(session: Session) -> Sample | None:
    return session.scalar(select(Sample).order_by(Sample.ts.desc()).limit(1))


def history(session: Session, range_: Range, now: datetime) -> list[Point]:
    duration, step = RANGES[range_]
    end = now - (now - EPOCH) % step
    start = end - duration + step

    bucket = func.date_bin(step, Sample.ts, EPOCH).label("bucket")
    rows = session.execute(
        select(
            bucket,
            func.avg(Sample.cpu_percent).label("cpu"),
            func.max(Sample.cpu_percent).label("cpu_max"),
            func.avg(100.0 * Sample.mem_used / Sample.mem_total).label("mem"),
            func.avg(100.0 * Sample.disk_used / Sample.disk_total).label("disk"),
            func.avg(Sample.temp_c).label("temp"),
        )
        .where(Sample.ts >= start, Sample.ts <= now)
        .group_by(bucket)
    )
    found = {
        row.bucket: Point(
            ts=row.bucket,
            cpu=row.cpu,
            cpu_max=row.cpu_max,
            mem=row.mem,
            disk=row.disk,
            temp=row.temp,
        )
        for row in rows
    }
    # Keep empty buckets so that outages show up as gaps in the charts.
    times = (start + i * step for i in range(duration // step))
    return [found.get(ts) or Point(ts=ts) for ts in times]


def prune(session: Session, keep_days: int, now: datetime) -> int:
    result = session.execute(delete(Sample).where(Sample.ts < now - timedelta(days=keep_days)))
    session.commit()
    return result.rowcount
