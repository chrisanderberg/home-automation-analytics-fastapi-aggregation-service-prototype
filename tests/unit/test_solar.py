"""Solar-derived clock projection tests."""

from collections.abc import Callable
from datetime import UTC, datetime

import pytest

from aggregation_service.domain.blob import BUCKETS_PER_WEEK
from aggregation_service.domain.buckets import BucketSpan
from aggregation_service.domain.solar import (
    UndefinedClockError,
    bucket_at_apparent_solar,
    bucket_at_mean_solar,
    bucket_at_unequal_hours,
    split_interval_apparent_solar,
    split_interval_mean_solar,
    split_interval_unequal_hours,
)
from aggregation_service.domain.timestamps import TimeError, epoch_millis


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


def test_invalid_coordinates_are_rejected() -> None:
    with pytest.raises(TimeError):
        bucket_at_mean_solar(0, float("nan"), 0)
    with pytest.raises(TimeError):
        bucket_at_apparent_solar(0, 0, 181)
