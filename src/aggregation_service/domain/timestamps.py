"""Strict API timestamps and the service's millisecond instant representation."""

import re
from datetime import UTC, datetime

_TIMESTAMP_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}(?:Z|[+-]\d{2}:\d{2})$"
)


class TimeError(ValueError):
    """Raised when timestamp, quarter, or clock data is invalid."""


def parse_timestamp(value: str) -> datetime:
    """Parse the public timestamp grammar and return its UTC instant.

    Validation is deliberately two-stage: the regular expression enforces the
    narrower API contract, then ``datetime`` verifies that the calendar value
    and offset are real. Python's parser alone accepts formats this API rejects.
    """

    if not _TIMESTAMP_PATTERN.fullmatch(value):
        raise TimeError("timestamp must use ISO 8601 with milliseconds and an explicit offset")
    # `datetime.fromisoformat` understands numeric offsets; translating `Z`
    # gives both UTC spellings one parser path after contract validation.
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


def from_epoch_millis(timestamp_ms: int) -> datetime:
    """Recover a UTC instant from the service's integer time representation."""

    return datetime.fromtimestamp(timestamp_ms / 1000, tz=UTC)


def validate_interval(start_ms: int, end_ms: int) -> None:
    """Require a non-empty half-open interval."""

    if end_ms <= start_ms:
        raise TimeError("interval end must be after start")
