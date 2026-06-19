"""The fixed weekly clock grid and civil-time interval allocation."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import IntEnum
from zoneinfo import ZoneInfo

from aggregation_service.domain.blob import BUCKETS_PER_WEEK
from aggregation_service.domain.timestamps import (
    TimeError,
    from_epoch_millis,
    validate_interval,
)

MILLIS_PER_MINUTE = 60_000
MILLIS_PER_BUCKET = 5 * MILLIS_PER_MINUTE


class Clock(IntEnum):
    """Stable storage order for the five parallel time coordinate systems."""

    UTC = 0
    LOCAL = 1
    MEAN_SOLAR = 2
    APPARENT_SOLAR = 3
    UNEQUAL_HOURS = 4


CLOCK_SLUGS = {
    Clock.UTC: "utc",
    Clock.LOCAL: "local",
    Clock.MEAN_SOLAR: "mean_solar",
    Clock.APPARENT_SOLAR: "apparent_solar",
    Clock.UNEQUAL_HOURS: "unequal_hours",
}


@dataclass(frozen=True)
class BucketSpan:
    """Elapsed real time attributed to one weekly five-minute bucket."""

    bucket: int
    millis: int


def bucket_label(bucket: int) -> str:
    """Render the stable reporting label for one weekly bucket."""

    if not 0 <= bucket < BUCKETS_PER_WEEK:
        raise TimeError("bucket index out of range")
    day, within_day = divmod(bucket, 288)
    start_minutes = within_day * 5
    end_minutes = start_minutes + 5
    day_names = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
    return (
        f"{day_names[day]} "
        f"{start_minutes // 60:02d}:{start_minutes % 60:02d}-"
        f"{end_minutes // 60:02d}:{end_minutes % 60:02d}"
    )


def bucket_at_utc(timestamp_ms: int) -> int:
    """Project an instant onto the UTC weekly schedule."""

    return bucket_from_datetime(from_epoch_millis(timestamp_ms))


def bucket_at_local(timestamp_ms: int, timezone: ZoneInfo) -> int:
    """Project an instant onto civil wall time in the configured zone."""

    return bucket_from_datetime(from_epoch_millis(timestamp_ms).astimezone(timezone))


def split_interval_utc(start_ms: int, end_ms: int) -> list[BucketSpan]:
    """Allocate real elapsed milliseconds across UTC weekly buckets."""

    return split_by_bucket_change(start_ms, end_ms, bucket_at_utc)


def split_interval_local(
    start_ms: int,
    end_ms: int,
    timezone: ZoneInfo,
) -> list[BucketSpan]:
    """Allocate elapsed time while preserving DST gaps and repeated wall hours.

    Bucket identity is evaluated from each UTC instant, so a fall-back fold may
    legitimately revisit an earlier local bucket instead of forcing bucket
    numbers to increase monotonically.
    """

    return split_by_bucket_change(
        start_ms,
        end_ms,
        lambda timestamp_ms: bucket_at_local(timestamp_ms, timezone),
    )


def split_by_bucket_change(
    start_ms: int,
    end_ms: int,
    bucket_at: Callable[[int], int],
    *,
    search_minutes: int = 10,
) -> list[BucketSpan]:
    """Split any clock whose bucket identity can be evaluated at an instant."""

    validate_interval(start_ms, end_ms)
    spans: list[BucketSpan] = []
    current = start_ms
    # Build a lossless partition: identify the current bucket, find the first
    # instant outside it, and record the real elapsed time between those points.
    while current < end_ms:
        bucket = bucket_at(current)
        boundary = next_bucket_change(current, bucket, bucket_at, search_minutes)
        boundary = min(boundary, end_ms)
        if boundary <= current:
            raise TimeError("bucket boundary did not advance")
        spans.append(BucketSpan(bucket, boundary - current))
        current = boundary
    return spans


def next_bucket_change(
    timestamp_ms: int,
    bucket: int,
    bucket_at: Callable[[int], int],
    search_minutes: int,
) -> int:
    """Find the earliest millisecond owned by a different clock bucket.

    A minute-by-minute scan brackets the change, then the bisection method
    locates the first changed millisecond efficiently. Exact earliest-boundary
    semantics matter for DST folds and the non-uniform unequal-hours clock.
    """

    low = timestamp_ms
    high = low + MILLIS_PER_MINUTE
    for _ in range(search_minutes):
        if bucket_at(high) != bucket:
            # Bisection is safe once the coarse scan has bracketed one boundary:
            # `low` still belongs to the current bucket and `high` does not.
            while high - low > 1:
                middle = low + (high - low) // 2
                if bucket_at(middle) == bucket:
                    low = middle
                else:
                    high = middle
            return high
        low = high
        high += MILLIS_PER_MINUTE
    raise TimeError("could not find the next bucket boundary")


def bucket_from_datetime(value: datetime) -> int:
    """Map a wall-clock reading into the shared Monday-based weekly grid."""

    return value.weekday() * 288 + value.hour * 12 + value.minute // 5
