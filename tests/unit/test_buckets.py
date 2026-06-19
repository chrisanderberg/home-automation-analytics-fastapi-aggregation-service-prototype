"""Weekly UTC and civil-time bucket tests."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from aggregation_service.domain.blob import BUCKETS_PER_WEEK
from aggregation_service.domain.buckets import (
    Clock,
    bucket_at_local,
    bucket_at_utc,
    bucket_label,
    split_interval_local,
    split_interval_utc,
)
from aggregation_service.domain.timestamps import TimeError, epoch_millis


@pytest.mark.parametrize(
    ("instant", "expected"),
    [
        (datetime(2020, 1, 6, 0, 0, tzinfo=UTC), 0),
        (datetime(2020, 1, 6, 0, 5, tzinfo=UTC), 1),
        (datetime(2020, 1, 6, 12, 34, tzinfo=UTC), 150),
        (datetime(2020, 1, 12, 23, 55, tzinfo=UTC), 2015),
    ],
)
def test_utc_bucket_goldens(instant: datetime, expected: int) -> None:
    assert bucket_at_utc(epoch_millis(instant)) == expected


def test_bucket_labels_include_week_end() -> None:
    assert bucket_label(0) == "Mon 00:00-00:05"
    assert bucket_label(2015) == "Sun 23:55-24:00"


def test_utc_split_conserves_elapsed_milliseconds() -> None:
    start = epoch_millis(datetime(2020, 1, 6, 0, 2, 30, tzinfo=UTC))
    end = start + 10 * 60_000

    spans = split_interval_utc(start, end)

    assert [(span.bucket, span.millis) for span in spans] == [
        (0, 150_000),
        (1, 300_000),
        (2, 150_000),
    ]


def test_local_split_preserves_spring_forward_elapsed_time() -> None:
    zone = ZoneInfo("America/Los_Angeles")
    start = epoch_millis(datetime(2020, 3, 8, 1, 30, tzinfo=zone))
    end = epoch_millis(datetime(2020, 3, 8, 3, 30, tzinfo=zone))

    spans = split_interval_local(start, end, zone)

    assert sum(span.millis for span in spans) == 60 * 60_000
    assert all(0 <= span.bucket < BUCKETS_PER_WEEK for span in spans)


def test_local_split_revisits_repeated_hour_during_fall_back() -> None:
    zone = ZoneInfo("America/Los_Angeles")
    start = epoch_millis(datetime(2020, 11, 1, 1, 55, tzinfo=zone, fold=0))
    end = start + 15 * 60_000

    spans = split_interval_local(start, end, zone)

    assert [span.bucket for span in spans] == [6 * 288 + 23, 6 * 288 + 12, 6 * 288 + 13]
    assert sum(span.millis for span in spans) == 15 * 60_000


def test_clock_indexes_are_canonical() -> None:
    assert list(Clock) == [
        Clock.UTC,
        Clock.LOCAL,
        Clock.MEAN_SOLAR,
        Clock.APPARENT_SOLAR,
        Clock.UNEQUAL_HOURS,
    ]


def test_invalid_interval_is_rejected() -> None:
    with pytest.raises(TimeError):
        split_interval_utc(10, 10)


def test_local_bucket_uses_configured_zone() -> None:
    instant = datetime(2025, 1, 6, 8, tzinfo=UTC)

    assert bucket_at_local(epoch_millis(instant), ZoneInfo("America/Los_Angeles")) == 0
    assert bucket_at_local(epoch_millis(instant), ZoneInfo("UTC")) == 96


def test_week_wrap_split_conserves_time() -> None:
    start = epoch_millis(datetime(2025, 1, 5, 23, 58, tzinfo=UTC))
    end = start + 7 * 60_000

    spans = split_interval_utc(start, end)

    assert [span.bucket for span in spans] == [2015, 0]
    assert sum(span.millis for span in spans) == 7 * 60_000
