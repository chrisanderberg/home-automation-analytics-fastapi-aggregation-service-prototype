"""Strict timestamp contract tests."""

from datetime import UTC

import pytest

from aggregation_service.domain.timestamps import TimeError, epoch_millis, parse_timestamp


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
    assert utc.tzinfo is UTC
    assert epoch_millis(utc) == 1_735_718_400_000
