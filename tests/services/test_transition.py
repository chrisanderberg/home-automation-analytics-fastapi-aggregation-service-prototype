"""Transition aggregation service tests."""

from collections.abc import Iterator
from zoneinfo import ZoneInfo

import pytest

from aggregation_service.domain.blob import CLOCK_COUNT
from aggregation_service.services.holding import ClockLocation
from aggregation_service.services.transition import TransitionService
from aggregation_service.storage import Store


@pytest.fixture
def service(database_url: str) -> Iterator[tuple[TransitionService, Store]]:
    """Provide transition aggregation with a known control and isolated storage."""

    store = Store(database_url)
    store.initialize()
    store.create_control("light", 3, None)
    location = ClockLocation(ZoneInfo("UTC"), 37.7749, -122.4194)
    yield TransitionService(store, location), store
    store.close()


def test_transition_increments_each_defined_clock_once(
    service: tuple[TransitionService, Store],
) -> None:
    transition, store = service

    transition.ingest(
        "light",
        "weekday",
        0,
        2,
        "2025-01-06T00:02:00.000Z",
    )

    blob = store.list_aggregates("light", "weekday")[0][1]
    assert (
        sum(
            blob.transition(0, 2, clock, bucket)
            for clock in range(CLOCK_COUNT)
            for bucket in range(2016)
        )
        == CLOCK_COUNT
    )
    assert (
        sum(
            blob.transition(2, 0, clock, bucket)
            for clock in range(CLOCK_COUNT)
            for bucket in range(2016)
        )
        == 0
    )


@pytest.mark.parametrize(
    ("from_state", "to_state"),
    [(-1, 1), (0, 3), (1, 1)],
)
def test_invalid_transition_does_not_create_model(
    service: tuple[TransitionService, Store],
    from_state: int,
    to_state: int,
) -> None:
    transition, store = service

    with pytest.raises(ValueError):
        transition.ingest(
            "light",
            "weekday",
            from_state,
            to_state,
            "2025-01-06T00:02:00.000Z",
        )

    assert not store.model_exists("light", "weekday")


def test_transition_uses_utc_quarter_at_exact_boundary(
    service: tuple[TransitionService, Store],
) -> None:
    transition, store = service

    transition.ingest(
        "light",
        "weekday",
        1,
        2,
        "2025-04-01T00:00:00.000Z",
    )

    assert store.list_aggregates("light", "weekday")[0][0] == 221
