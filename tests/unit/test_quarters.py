"""UTC quarter representation and interval ownership tests."""

from datetime import UTC, datetime

import pytest

from aggregation_service.domain.quarters import (
    format_quarter,
    parse_quarter,
    quarter_index_at,
    split_by_utc_quarter,
)
from aggregation_service.domain.timestamps import TimeError, epoch_millis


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
