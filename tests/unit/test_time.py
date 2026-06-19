"""Timestamp, quarter, and five-clock bucketing tests."""

from collections.abc import Callable
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from aggregation_service.domain.blob import BUCKETS_PER_WEEK
from aggregation_service.domain.time import (
    BucketSpan,
    Clock,
    TimeError,
    UndefinedClockError,
    bucket_at_apparent_solar,
    bucket_at_local,
    bucket_at_mean_solar,
    bucket_at_unequal_hours,
    bucket_at_utc,
    bucket_label,
    epoch_millis,
    format_quarter,
    parse_quarter,
    parse_timestamp,
    quarter_index_at,
    split_by_utc_quarter,
    split_interval_apparent_solar,
    split_interval_local,
    split_interval_mean_solar,
    split_interval_unequal_hours,
    split_interval_utc,
)


@pytest.mark.parametrize(
    "value",
    [
        "2025-01-01T00:00:00Z",
        "2025-01-01T00:00:00.00Z",
        "2025-01-01T00:00:00.0000Z",
        "2025-01-01 00:00:00.000Z",
        "2025-01-01T00:00:00.000",
        "2025-01-01T00:00:00.000+0800",
    ],
)
def test_timestamp_parser_rejects_non_contract_formats(value: str) -> None:
    with pytest.raises(TimeError):
        parse_timestamp(value)


def test_timestamp_parser_normalizes_equivalent_offsets() -> None:
    utc = parse_timestamp("2025-01-01T08:00:00.000Z")
    offset = parse_timestamp("2025-01-01T00:00:00.000-08:00")

    assert utc == offset
    assert epoch_millis(utc) == 1_735_718_400_000


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1970-Q1", 0),
        ("2024-Q1", 216),
        ("2024-Q4", 219),
        ("2025-Q1", 220),
    ],
)
def test_quarter_parse_and_format(value: str, expected: int) -> None:
    assert parse_quarter(value) == expected
    assert format_quarter(expected) == value


@pytest.mark.parametrize("value", ["2025-Q0", "2025-Q5", "25-Q1", "2025-q1", "2025-Q01"])
def test_quarter_parser_is_strict(value: str) -> None:
    with pytest.raises(TimeError):
        parse_quarter(value)


def test_quarter_split_is_half_open_and_crosses_year() -> None:
    start = epoch_millis(datetime(2024, 12, 31, 23, 59, tzinfo=UTC))
    end = epoch_millis(datetime(2025, 1, 1, 0, 1, tzinfo=UTC))

    spans = split_by_utc_quarter(start, end)

    assert [(span.quarter_index, span.end_ms - span.start_ms) for span in spans] == [
        (219, 60_000),
        (220, 60_000),
    ]
    assert quarter_index_at(end) == 220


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


def test_solar_bucket_goldens() -> None:
    timestamp = epoch_millis(datetime(2020, 6, 1, 12, tzinfo=UTC))

    assert bucket_at_mean_solar(timestamp, 37.7749, -122.4194) == 46
    assert bucket_at_apparent_solar(timestamp, 37.7749, -122.4194) == 46
    assert bucket_at_unequal_hours(timestamp, 37.7749, -122.4194) == 59


def test_polar_night_only_invalidates_unequal_hours() -> None:
    timestamp = epoch_millis(datetime(2020, 12, 21, 12, tzinfo=UTC))

    assert 0 <= bucket_at_mean_solar(timestamp, 78.2232, 15.6469) < BUCKETS_PER_WEEK
    assert 0 <= bucket_at_apparent_solar(timestamp, 78.2232, 15.6469) < BUCKETS_PER_WEEK
    with pytest.raises(UndefinedClockError):
        bucket_at_unequal_hours(timestamp, 78.2232, 15.6469)


@pytest.mark.parametrize(
    "splitter",
    [
        split_interval_mean_solar,
        split_interval_apparent_solar,
        split_interval_unequal_hours,
    ],
)
def test_solar_splits_conserve_elapsed_time(
    splitter: Callable[[int, int, float, float], list[BucketSpan]],
) -> None:
    start = epoch_millis(datetime(2020, 6, 1, 12, 2, tzinfo=UTC))
    end = start + 20 * 60_000

    spans = splitter(start, end, 37.7749, -122.4194)

    assert sum(span.millis for span in spans) == end - start
    assert all(0 <= span.bucket < BUCKETS_PER_WEEK for span in spans)


def test_clock_indexes_are_canonical() -> None:
    assert list(Clock) == [
        Clock.UTC,
        Clock.LOCAL,
        Clock.MEAN_SOLAR,
        Clock.APPARENT_SOLAR,
        Clock.UNEQUAL_HOURS,
    ]


def test_invalid_intervals_and_coordinates_are_rejected() -> None:
    with pytest.raises(TimeError):
        split_interval_utc(10, 10)
    with pytest.raises(TimeError):
        bucket_at_mean_solar(0, float("nan"), 0)
    with pytest.raises(TimeError):
        bucket_at_apparent_solar(0, 0, 181)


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
