"""UTC calendar-quarter labels, indexes, and interval ownership."""

import re
from dataclasses import dataclass
from datetime import UTC, datetime

from aggregation_service.domain.timestamps import (
    TimeError,
    epoch_millis,
    from_epoch_millis,
    validate_interval,
)

_QUARTER_PATTERN = re.compile(r"^(\d{4})-Q([1-4])$")


@dataclass(frozen=True)
class QuarterSpan:
    """One half-open interval wholly owned by a single UTC calendar quarter."""

    quarter_index: int
    start_ms: int
    end_ms: int


def parse_quarter(value: str) -> int:
    """Translate the public quarter label into its compact sortable index.

    Numbering quarters from 1970-Q1 produces a monotonic integer that SQLite can
    range-query directly without storing or comparing year/quarter tuples.
    """

    match = _QUARTER_PATTERN.fullmatch(value)
    if match is None:
        raise TimeError("quarter must use YYYY-Q1 through YYYY-Q4")
    year = int(match.group(1))
    return (year - 1970) * 4 + int(match.group(2)) - 1


def format_quarter(quarter_index: int) -> str:
    """Translate a stored quarter index back into the public label."""

    year, offset = divmod(quarter_index, 4)
    return f"{1970 + year:04d}-Q{offset + 1}"


def quarter_index_at(timestamp_ms: int) -> int:
    """Identify the UTC seasonal window that owns an instant."""

    instant = from_epoch_millis(timestamp_ms)
    quarter_number = (instant.month - 1) // 3
    return (instant.year - 1970) * 4 + quarter_number


def split_by_utc_quarter(start_ms: int, end_ms: int) -> list[QuarterSpan]:
    """Partition an interval so each result belongs to one aggregate row.

    The interval is half-open, so an instant exactly on a quarter boundary is
    owned by the new quarter and time is never counted in both seasonal rows.
    """

    validate_interval(start_ms, end_ms)
    spans: list[QuarterSpan] = []
    current = start_ms
    # Each pass identifies the quarter owning `current` and ends the span at
    # either that quarter's next boundary or the request's end.
    while current < end_ms:
        instant = from_epoch_millis(current)
        quarter_index = quarter_index_at(current)
        quarter_number = (instant.month - 1) // 3
        next_month = (quarter_number + 1) * 3 + 1
        next_year = instant.year
        if next_month > 12:
            next_month = 1
            next_year += 1
        boundary = epoch_millis(datetime(next_year, next_month, 1, tzinfo=UTC))
        boundary = min(boundary, end_ms)
        spans.append(QuarterSpan(quarter_index, current, boundary))
        current = boundary
    return spans
