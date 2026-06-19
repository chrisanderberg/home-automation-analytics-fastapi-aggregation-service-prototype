"""Solar-derived clock projections and their interval allocation."""

import math
from collections.abc import Callable
from datetime import datetime, timedelta

from aggregation_service.domain.buckets import (
    MILLIS_PER_BUCKET,
    MILLIS_PER_MINUTE,
    BucketSpan,
    bucket_at_utc,
    bucket_from_datetime,
    split_by_bucket_change,
)
from aggregation_service.domain.timestamps import (
    TimeError,
    epoch_millis,
    from_epoch_millis,
    validate_interval,
)


class UndefinedClockError(TimeError):
    """Raised when unequal hours are undefined for a polar day or night."""


def bucket_at_mean_solar(timestamp_ms: int, latitude: float, longitude: float) -> int:
    """Project an instant onto longitude-adjusted mean solar time.

    Mean solar time uses the standard four minutes per degree of longitude,
    reflecting Earth's nominal 360-degree rotation over 24 hours.
    """

    validate_coordinates(latitude, longitude)
    adjusted = from_epoch_millis(timestamp_ms) + timedelta(minutes=longitude * 4)
    return bucket_from_datetime(adjusted)


def bucket_at_apparent_solar(timestamp_ms: int, latitude: float, longitude: float) -> int:
    """Project an instant onto sun-corrected apparent solar time.

    The equation-of-time correction accounts for the seasonal difference
    between uniform mean solar time and the apparent motion of the sun.
    """

    validate_coordinates(latitude, longitude)
    instant = from_epoch_millis(timestamp_ms)
    adjusted = instant + timedelta(minutes=longitude * 4 + equation_of_time_minutes(instant))
    return bucket_from_datetime(adjusted)


def bucket_at_unequal_hours(timestamp_ms: int, latitude: float, longitude: float) -> int:
    """Project an instant onto seasonally normalized daylight and night hours.

    Daylight and darkness are each stretched onto twelve equal pseudo-hours.
    This retains the historical unequal-hours concept while keeping every date
    on the same 24-hour, 288-bucket reporting grid.
    """

    validate_coordinates(latitude, longitude)
    instant = from_epoch_millis(timestamp_ms)
    adjusted = instant + timedelta(minutes=longitude * 4 + equation_of_time_minutes(instant))
    day_start = adjusted.replace(hour=0, minute=0, second=0, microsecond=0)
    solar_minutes = (adjusted - day_start).total_seconds() / 60
    sunrise, sunset = sunrise_sunset_solar_minutes(day_start, latitude)
    day_length = sunset - sunrise
    night_length = 1440 - day_length
    if day_length <= 0 or night_length <= 0:
        raise UndefinedClockError("unequal hours are undefined")

    # Noon-to-midnight in pseudo-time represents daylight; the other half
    # represents night. Sunrise therefore maps to 06:00 and sunset to 18:00.
    if sunrise <= solar_minutes < sunset:
        pseudo_minutes = 360 + ((solar_minutes - sunrise) / day_length) * 720
    else:
        if solar_minutes >= sunset:
            night_fraction = (solar_minutes - sunset) / night_length
        else:
            night_fraction = (solar_minutes + 1440 - sunset) / night_length
        pseudo_minutes = 1080 + night_fraction * 720
        if pseudo_minutes >= 1440:
            pseudo_minutes -= 1440

    return adjusted.weekday() * 288 + int(pseudo_minutes) // 5


def split_interval_mean_solar(
    start_ms: int,
    end_ms: int,
    latitude: float,
    longitude: float,
) -> list[BucketSpan]:
    """Allocate real elapsed milliseconds across mean-solar weekly buckets."""

    validate_coordinates(latitude, longitude)
    return split_with_offset(start_ms, end_ms, lambda _timestamp: longitude * 4)


def split_interval_apparent_solar(
    start_ms: int,
    end_ms: int,
    latitude: float,
    longitude: float,
) -> list[BucketSpan]:
    """Allocate elapsed time across the slowly varying apparent-solar clock.

    The equation-of-time offset is evaluated for each span. Over a five-minute
    bucket it changes negligibly, while recalculating at each boundary prevents
    that approximation from accumulating across a long interval.
    """

    validate_coordinates(latitude, longitude)
    return split_with_offset(
        start_ms,
        end_ms,
        lambda timestamp: longitude * 4 + equation_of_time_minutes(from_epoch_millis(timestamp)),
    )


def split_interval_unequal_hours(
    start_ms: int,
    end_ms: int,
    latitude: float,
    longitude: float,
) -> list[BucketSpan]:
    """Allocate elapsed time across unequal-hour buckets.

    Unequal-hour boundaries are not a fixed duration in real time, so this path
    uses bucket-change detection and bisection rather than adding five minutes.
    """

    validate_coordinates(latitude, longitude)
    return split_by_bucket_change(
        start_ms,
        end_ms,
        lambda timestamp_ms: bucket_at_unequal_hours(
            timestamp_ms,
            latitude,
            longitude,
        ),
        search_minutes=400,
    )


def split_with_offset(
    start_ms: int,
    end_ms: int,
    offset_minutes: Callable[[int], float],
) -> list[BucketSpan]:
    """Split a clock represented as a locally stable offset from UTC.

    Boundaries are found in the adjusted clock frame and translated back to
    UTC, which keeps stored durations based on real elapsed milliseconds.
    """

    validate_interval(start_ms, end_ms)
    spans: list[BucketSpan] = []
    current = start_ms
    # Treat the solar clock as an adjusted wall clock for one span at a time:
    # find its next five-minute boundary there, then translate it back to UTC.
    while current < end_ms:
        offset = offset_minutes(current)
        adjusted_ms = current + int(offset * MILLIS_PER_MINUTE)
        bucket = bucket_at_utc(adjusted_ms)
        adjusted = from_epoch_millis(adjusted_ms)
        minute = (adjusted.minute // 5 + 1) * 5
        if minute == 60:
            adjusted_boundary = adjusted.replace(minute=0, second=0, microsecond=0) + timedelta(
                hours=1
            )
        else:
            adjusted_boundary = adjusted.replace(minute=minute, second=0, microsecond=0)
        boundary = epoch_millis(adjusted_boundary) - int(offset * MILLIS_PER_MINUTE)
        if boundary <= current:
            boundary = current + MILLIS_PER_BUCKET
        boundary = min(boundary, end_ms)
        spans.append(BucketSpan(bucket, boundary - current))
        current = boundary
    return spans


def validate_coordinates(latitude: float, longitude: float) -> None:
    """Require finite geographic coordinates meaningful to solar projection."""

    if not math.isfinite(latitude) or not math.isfinite(longitude):
        raise TimeError("coordinates must be finite")
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise TimeError("coordinates out of range")


def equation_of_time_minutes(day: datetime) -> float:
    """Approximate apparent-minus-mean solar time with a Fourier series.

    This is the NOAA-style fractional-year approximation preserved from the
    previous implementation; it is deterministic and sufficiently precise for
    five-minute schedule buckets.
    """

    gamma = fractional_year(day)
    return 229.18 * (
        0.000075
        + 0.001868 * math.cos(gamma)
        - 0.032077 * math.sin(gamma)
        - 0.014615 * math.cos(2 * gamma)
        - 0.040849 * math.sin(2 * gamma)
    )


def solar_declination(day: datetime) -> float:
    """Approximate solar declination with the companion Fourier series."""

    gamma = fractional_year(day)
    return (
        0.006918
        - 0.399912 * math.cos(gamma)
        + 0.070257 * math.sin(gamma)
        - 0.006758 * math.cos(2 * gamma)
        + 0.000907 * math.sin(2 * gamma)
        - 0.002697 * math.cos(3 * gamma)
        + 0.00148 * math.sin(3 * gamma)
    )


def fractional_year(day: datetime) -> float:
    """Represent a date as the annual phase used by the solar approximations."""

    year_day = day.timetuple().tm_yday
    return 2 * math.pi / 365 * (year_day - 1 + (day.hour - 12) / 24)


def sunrise_sunset_solar_minutes(day: datetime, latitude: float) -> tuple[float, float]:
    """Estimate sunrise and sunset using the standard solar-zenith method.

    A cosine outside ``[-1, 1]`` represents polar day or polar night, where no
    sunrise/sunset pair exists and the unequal-hours clock is undefined.
    """

    declination = solar_declination(day)
    latitude_radians = math.radians(latitude)
    solar_zenith = math.radians(90.833)
    cosine_hour_angle = math.cos(solar_zenith) / (
        math.cos(latitude_radians) * math.cos(declination)
    ) - math.tan(latitude_radians) * math.tan(declination)
    if cosine_hour_angle > 1 or cosine_hour_angle < -1:
        raise UndefinedClockError("unequal hours are undefined")
    hour_angle_degrees = math.degrees(math.acos(cosine_hour_angle))
    return 720 - 4 * hour_angle_degrees, 720 + 4 * hour_angle_degrees
