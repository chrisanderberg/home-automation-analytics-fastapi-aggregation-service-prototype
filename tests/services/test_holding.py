"""Holding aggregation service tests."""

from collections.abc import Iterator
from zoneinfo import ZoneInfo

import pytest

from aggregation_service.domain.blob import CLOCK_COUNT
from aggregation_service.services.holding import ClockLocation, HoldingService
from aggregation_service.storage import Store
from aggregation_service.storage.errors import UnknownControlError


@pytest.fixture
def service(database_url: str) -> Iterator[tuple[HoldingService, Store]]:
    """Provide holding aggregation with a known control and isolated storage."""

    store = Store(database_url)
    store.initialize()
    store.create_control("light", 2, None)
    location = ClockLocation(ZoneInfo("UTC"), 37.7749, -122.4194)
    yield HoldingService(store, location), store
    store.close()


def test_holding_updates_every_clock_and_exact_elapsed_time(
    service: tuple[HoldingService, Store],
) -> None:
    holding, store = service

    holding.ingest(
        "light",
        "weekday",
        1,
        "2025-01-06T00:00:00.000Z",
        "2025-01-06T00:05:00.000Z",
    )

    blob = store.list_aggregates("light", "weekday")[0][1]
    assert (
        sum(
            blob.holding(1, clock, bucket) for clock in range(CLOCK_COUNT) for bucket in range(2016)
        )
        == CLOCK_COUNT * 300_000
    )


def test_holding_crossing_quarter_updates_both_rows(
    service: tuple[HoldingService, Store],
) -> None:
    holding, store = service

    holding.ingest(
        "light",
        "weekday",
        0,
        "2025-03-31T23:59:00.000Z",
        "2025-04-01T00:01:00.000Z",
    )

    aggregates = store.list_aggregates("light", "weekday")
    assert [quarter for quarter, _blob in aggregates] == [220, 221]
    assert [
        sum(blob.holding(0, 0, bucket) for bucket in range(2016)) for _quarter, blob in aggregates
    ] == [60_000, 60_000]


def test_invalid_holding_does_not_create_model(
    service: tuple[HoldingService, Store],
) -> None:
    holding, store = service

    with pytest.raises(ValueError):
        holding.ingest(
            "light",
            "weekday",
            2,
            "2025-01-06T00:00:00.000Z",
            "2025-01-06T00:05:00.000Z",
        )

    assert not store.model_exists("light", "weekday")


def test_unknown_control_is_rejected(service: tuple[HoldingService, Store]) -> None:
    holding, _store = service

    with pytest.raises(UnknownControlError):
        holding.ingest(
            "missing",
            "weekday",
            0,
            "2025-01-06T00:00:00.000Z",
            "2025-01-06T00:05:00.000Z",
        )
