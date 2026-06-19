"""Strict timestamps, UTC quarters, and five-clock bucket projections."""

import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import IntEnum
from zoneinfo import ZoneInfo

from aggregation_service.domain.blob import BUCKETS_PER_WEEK

_TIMESTAMP_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}(?:Z|[+-]\d{2}:\d{2})$"
)
_QUARTER_PATTERN = re.compile(r"^(\d{4})-Q([1-4])$")
_MILLIS_PER_MINUTE = 60_000
_MILLIS_PER_BUCKET = 5 * _MILLIS_PER_MINUTE


class TimeError(ValueError):
    """Raised when timestamp, quarter, or clock data is invalid."""


class UndefinedClockError(TimeError):
    """Raised when unequal hours are undefined for a polar day or night."""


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
class QuarterSpan:
    """One half-open interval wholly owned by a single UTC calendar quarter."""

    quarter_index: int
    start_ms: int
    end_ms: int


@dataclass(frozen=True)
class BucketSpan:
    """Elapsed real time attributed to one weekly five-minute bucket."""

    bucket: int
    millis: int


def parse_timestamp(value: str) -> datetime:
    """Parse the API timestamp grammar and normalize the instant to UTC."""

    if not _TIMESTAMP_PATTERN.fullmatch(value):
        raise TimeError("timestamp must use ISO 8601 with milliseconds and an explicit offset")
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise TimeError("timestamp is not a valid calendar instant") from exc
    return parsed.astimezone(UTC)


def epoch_millis(value: datetime) -> int:
    """Represent a timezone-aware instant at the service's millisecond precision."""

    if value.tzinfo is None:
        raise TimeError("timestamp must be timezone-aware")
    return int(value.timestamp() * 1000)


def parse_quarter(value: str) -> int:
    """Translate the public quarter label into its compact sortable index."""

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

    instant = _from_millis(timestamp_ms)
    quarter_number = (instant.month - 1) // 3
    return (instant.year - 1970) * 4 + quarter_number


def split_by_utc_quarter(start_ms: int, end_ms: int) -> list[QuarterSpan]:
    """Partition an interval so each result belongs to one aggregate row."""

    _validate_interval(start_ms, end_ms)
    spans: list[QuarterSpan] = []
    current = start_ms
    while current < end_ms:
        instant = _from_millis(current)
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

    return _bucket_from_datetime(_from_millis(timestamp_ms))


def bucket_at_local(timestamp_ms: int, timezone: ZoneInfo) -> int:
    """Project an instant onto civil wall time in the configured zone."""

    return _bucket_from_datetime(_from_millis(timestamp_ms).astimezone(timezone))


def bucket_at_mean_solar(timestamp_ms: int, latitude: float, longitude: float) -> int:
    """Project an instant onto longitude-adjusted mean solar time."""

    _validate_coordinates(latitude, longitude)
    adjusted = _from_millis(timestamp_ms) + timedelta(minutes=longitude * 4)
    return _bucket_from_datetime(adjusted)


def bucket_at_apparent_solar(timestamp_ms: int, latitude: float, longitude: float) -> int:
    """Project an instant onto sun-corrected apparent solar time."""

    _validate_coordinates(latitude, longitude)
    instant = _from_millis(timestamp_ms)
    adjusted = instant + timedelta(minutes=longitude * 4 + _equation_of_time_minutes(instant))
    return _bucket_from_datetime(adjusted)


def bucket_at_unequal_hours(timestamp_ms: int, latitude: float, longitude: float) -> int:
    """Project an instant onto seasonally normalized daylight and night hours."""

    _validate_coordinates(latitude, longitude)
    instant = _from_millis(timestamp_ms)
    adjusted = instant + timedelta(minutes=longitude * 4 + _equation_of_time_minutes(instant))
    day_start = adjusted.replace(hour=0, minute=0, second=0, microsecond=0)
    solar_minutes = (adjusted - day_start).total_seconds() / 60
    sunrise, sunset = _sunrise_sunset_solar_minutes(day_start, latitude)
    day_length = sunset - sunrise
    night_length = 1440 - day_length
    if day_length <= 0 or night_length <= 0:
        raise UndefinedClockError("unequal hours are undefined")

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

    day_index = adjusted.weekday()
    return day_index * 288 + int(pseudo_minutes) // 5


def split_interval_utc(start_ms: int, end_ms: int) -> list[BucketSpan]:
    """Allocate real elapsed milliseconds across UTC weekly buckets."""

    return _split_by_bucket_change(start_ms, end_ms, bucket_at_utc)


def split_interval_local(
    start_ms: int,
    end_ms: int,
    timezone: ZoneInfo,
) -> list[BucketSpan]:
    """Allocate real elapsed milliseconds across civil-time weekly buckets."""

    return _split_by_bucket_change(
        start_ms,
        end_ms,
        lambda timestamp_ms: bucket_at_local(timestamp_ms, timezone),
    )


def split_interval_mean_solar(
    start_ms: int,
    end_ms: int,
    latitude: float,
    longitude: float,
) -> list[BucketSpan]:
    """Allocate real elapsed milliseconds across mean-solar weekly buckets."""

    _validate_coordinates(latitude, longitude)
    return _split_with_offset(start_ms, end_ms, lambda _timestamp: longitude * 4)


def split_interval_apparent_solar(
    start_ms: int,
    end_ms: int,
    latitude: float,
    longitude: float,
) -> list[BucketSpan]:
    """Allocate real elapsed milliseconds across apparent-solar weekly buckets."""

    _validate_coordinates(latitude, longitude)
    return _split_with_offset(
        start_ms,
        end_ms,
        lambda timestamp: longitude * 4 + _equation_of_time_minutes(_from_millis(timestamp)),
    )


def split_interval_unequal_hours(
    start_ms: int,
    end_ms: int,
    latitude: float,
    longitude: float,
) -> list[BucketSpan]:
    """Allocate real elapsed milliseconds across unequal-hour weekly buckets."""

    _validate_coordinates(latitude, longitude)
    return _split_by_bucket_change(
        start_ms,
        end_ms,
        lambda timestamp_ms: bucket_at_unequal_hours(
            timestamp_ms,
            latitude,
            longitude,
        ),
        search_minutes=400,
    )


def _split_by_bucket_change(
    start_ms: int,
    end_ms: int,
    bucket_at: Callable[[int], int],
    *,
    search_minutes: int = 10,
) -> list[BucketSpan]:
    """Split any clock whose bucket identity can be evaluated at an instant."""

    _validate_interval(start_ms, end_ms)
    spans: list[BucketSpan] = []
    current = start_ms
    while current < end_ms:
        bucket = bucket_at(current)
        boundary = _next_bucket_change(current, bucket, bucket_at, search_minutes)
        boundary = min(boundary, end_ms)
        if boundary <= current:
            raise TimeError("bucket boundary did not advance")
        spans.append(BucketSpan(bucket, boundary - current))
        current = boundary
    return spans


def _next_bucket_change(
    timestamp_ms: int,
    bucket: int,
    bucket_at: Callable[[int], int],
    search_minutes: int,
) -> int:
    """Find the earliest later instant owned by a different clock bucket."""

    low = timestamp_ms
    high = low + _MILLIS_PER_MINUTE
    for _ in range(search_minutes):
        if bucket_at(high) != bucket:
            while high - low > 1:
                middle = low + (high - low) // 2
                if bucket_at(middle) == bucket:
                    low = middle
                else:
                    high = middle
            return high
        low = high
        high += _MILLIS_PER_MINUTE
    raise TimeError("could not find the next bucket boundary")


def _split_with_offset(
    start_ms: int,
    end_ms: int,
    offset_minutes: Callable[[int], float],
) -> list[BucketSpan]:
    """Split a clock represented as an offset from UTC wall time."""

    _validate_interval(start_ms, end_ms)
    spans: list[BucketSpan] = []
    current = start_ms
    while current < end_ms:
        offset = offset_minutes(current)
        adjusted_ms = current + int(offset * _MILLIS_PER_MINUTE)
        bucket = bucket_at_utc(adjusted_ms)
        adjusted = _from_millis(adjusted_ms)
        minute = (adjusted.minute // 5 + 1) * 5
        if minute == 60:
            adjusted_boundary = adjusted.replace(minute=0, second=0, microsecond=0) + timedelta(
                hours=1
            )
        else:
            adjusted_boundary = adjusted.replace(minute=minute, second=0, microsecond=0)
        boundary = epoch_millis(adjusted_boundary) - int(offset * _MILLIS_PER_MINUTE)
        if boundary <= current:
            boundary = current + _MILLIS_PER_BUCKET
        boundary = min(boundary, end_ms)
        spans.append(BucketSpan(bucket, boundary - current))
        current = boundary
    return spans


def _bucket_from_datetime(value: datetime) -> int:
    """Map a wall-clock reading into the shared Monday-based weekly grid."""

    return value.weekday() * 288 + value.hour * 12 + value.minute // 5


def _from_millis(timestamp_ms: int) -> datetime:
    """Recover a UTC instant from the service's integer time representation."""

    return datetime.fromtimestamp(timestamp_ms / 1000, tz=UTC)


def _validate_interval(start_ms: int, end_ms: int) -> None:
    """Require a non-empty half-open interval."""

    if end_ms <= start_ms:
        raise TimeError("interval end must be after start")


def _validate_coordinates(latitude: float, longitude: float) -> None:
    """Require finite geographic coordinates meaningful to solar projection."""

    if not math.isfinite(latitude) or not math.isfinite(longitude):
        raise TimeError("coordinates must be finite")
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise TimeError("coordinates out of range")


def _equation_of_time_minutes(day: datetime) -> float:
    """Approximate apparent solar time's seasonal offset from mean solar time."""

    gamma = _fractional_year(day)
    return 229.18 * (
        0.000075
        + 0.001868 * math.cos(gamma)
        - 0.032077 * math.sin(gamma)
        - 0.014615 * math.cos(2 * gamma)
        - 0.040849 * math.sin(2 * gamma)
    )


def _solar_declination(day: datetime) -> float:
    """Approximate the sun's seasonal angle relative to Earth's equator."""

    gamma = _fractional_year(day)
    return (
        0.006918
        - 0.399912 * math.cos(gamma)
        + 0.070257 * math.sin(gamma)
        - 0.006758 * math.cos(2 * gamma)
        + 0.000907 * math.sin(2 * gamma)
        - 0.002697 * math.cos(3 * gamma)
        + 0.00148 * math.sin(3 * gamma)
    )


def _fractional_year(day: datetime) -> float:
    """Represent a date as the annual phase used by the solar approximations."""

    year_day = day.timetuple().tm_yday
    return 2 * math.pi / 365 * (year_day - 1 + (day.hour - 12) / 24)


def _sunrise_sunset_solar_minutes(day: datetime, latitude: float) -> tuple[float, float]:
    """Estimate solar-day boundaries or report that unequal hours are undefined."""

    declination = _solar_declination(day)
    latitude_radians = math.radians(latitude)
    solar_zenith = math.radians(90.833)
    cosine_hour_angle = math.cos(solar_zenith) / (
        math.cos(latitude_radians) * math.cos(declination)
    ) - math.tan(latitude_radians) * math.tan(declination)
    if cosine_hour_angle > 1 or cosine_hour_angle < -1:
        raise UndefinedClockError("unequal hours are undefined")
    hour_angle_degrees = math.degrees(math.acos(cosine_hour_angle))
    return 720 - 4 * hour_angle_degrees, 720 + 4 * hour_angle_degrees
