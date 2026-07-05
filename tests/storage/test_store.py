"""Canonical PostgreSQL storage tests."""

import threading
from collections.abc import Iterator

import psycopg
import pytest

from aggregation_service.domain.blob import AggregateBlob, hold_index
from aggregation_service.storage import Store
from aggregation_service.storage.errors import (
    DuplicateControlError,
    StorageIntegrityError,
    UnknownControlError,
    UnknownModelError,
)


@pytest.fixture
def store(database_url: str) -> Iterator[Store]:
    """Provide one initialized canonical database per storage test."""

    result = Store(database_url, retry_delay_seconds=0.001)
    result.initialize()
    yield result
    result.close()


def test_schema_initialization_is_idempotent_and_exact(store: Store) -> None:
    store.initialize()
    with psycopg.connect(store.database_url) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'public'
                  AND table_name IN ('controls', 'models', 'aggregates')
                """
            )
        }
        foreign_keys = connection.execute(
            """
            SELECT COUNT(*)
            FROM pg_constraint
            WHERE contype = 'f'
              AND conrelid IN ('models'::regclass, 'aggregates'::regclass)
            """
        ).fetchone()

    assert tables == {"controls", "models", "aggregates"}
    assert foreign_keys == (3,)


def test_control_round_trip_and_duplicate_rejection(store: Store) -> None:
    created = store.create_control("light", 3, ["off", "dim", "bright"])

    assert store.get_control("light") == created
    with pytest.raises(DuplicateControlError):
        store.create_control("light", 3, None)


@pytest.mark.parametrize(
    ("control_id", "num_states", "labels"),
    [
        ("", 2, None),
        (" light", 2, None),
        ("light", 1, None),
        ("light", 11, None),
        ("light", 2, ["off"]),
        ("light", 2, ["off", ""]),
    ],
)
def test_invalid_control_metadata_is_rejected(
    store: Store,
    control_id: str,
    num_states: int,
    labels: list[str] | None,
) -> None:
    with pytest.raises(ValueError):
        store.create_control(control_id, num_states, labels)


def test_unknown_control_and_model_are_distinct(store: Store) -> None:
    with pytest.raises(UnknownControlError):
        store.get_control("missing")

    store.create_control("light", 2, None)
    with pytest.raises(UnknownModelError):
        store.list_aggregates("light", "missing")


def test_successful_mutation_registers_model_and_updates_blob(store: Store) -> None:
    store.create_control("light", 2, None)

    def updater(quarter: int, blob: AggregateBlob) -> None:
        """Populate a recognizable counter in the requested seasonal window."""

        assert quarter == 220
        blob.add_holding(1, 0, 7, 500)

    store.mutate_aggregates("light", "weekday", [220], updater)
    aggregates = store.list_aggregates("light", "weekday")

    assert store.model_exists("light", "weekday")
    assert len(aggregates) == 1
    assert aggregates[0][1].holding(1, 0, 7) == 500


def test_failed_mutation_rolls_back_model_and_all_quarters(store: Store) -> None:
    store.create_control("light", 2, None)

    def updater(quarter: int, blob: AggregateBlob) -> None:
        """Simulate a request that fails after touching more than one quarter."""

        blob.add_holding(0, 0, 0, 1)
        if quarter == 221:
            raise RuntimeError("forced failure")

    with pytest.raises(RuntimeError, match="forced failure"):
        store.mutate_aggregates("light", "weekday", [220, 221], updater)

    assert not store.model_exists("light", "weekday")
    with psycopg.connect(store.database_url) as connection:
        aggregate_count = connection.execute("SELECT COUNT(*) FROM aggregates").fetchone()
    assert aggregate_count == (0,)


def test_range_query_is_inclusive(store: Store) -> None:
    store.create_control("light", 2, None)
    store.mutate_aggregates("light", "weekday", [219, 220, 221], lambda _q, _b: None)

    selected = store.list_aggregates("light", "weekday", 220, 221)

    assert [quarter for quarter, _blob in selected] == [220, 221]


def test_corrupt_blob_is_rejected_on_read(store: Store) -> None:
    store.create_control("light", 2, None)
    store.mutate_aggregates("light", "weekday", [220], lambda _q, _b: None)
    with psycopg.connect(store.database_url) as connection:
        connection.execute("UPDATE aggregates SET blob = %s", (b"\x00",))

    with pytest.raises(StorageIntegrityError):
        store.list_aggregates("light", "weekday")


def test_concurrent_mutations_do_not_lose_updates(store: Store) -> None:
    store.create_control("light", 2, None)
    failures: list[BaseException] = []

    def increment(_quarter: int, blob: AggregateBlob) -> None:
        """Represent one concurrent writer's contribution."""

        blob.add_holding(0, 0, 0, 1)

    def worker() -> None:
        """Capture thread failures without hiding them from the parent test."""

        try:
            store.mutate_aggregates(
                "light",
                "weekday",
                [220],
                increment,
            )
        except BaseException as exc:
            failures.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert failures == []
    blob = store.list_aggregates("light", "weekday")[0][1]
    assert blob.get(hold_index(0, 0, 0, 2)) == 8


def test_cascade_removes_models_and_aggregates(store: Store) -> None:
    store.create_control("light", 2, None)
    store.mutate_aggregates("light", "weekday", [220], lambda _q, _b: None)
    with psycopg.connect(store.database_url) as connection:
        connection.execute("DELETE FROM controls WHERE control_id = 'light'")
        models = connection.execute("SELECT COUNT(*) FROM models").fetchone()
        aggregates = connection.execute("SELECT COUNT(*) FROM aggregates").fetchone()

    assert models == (0,)
    assert aggregates == (0,)


def test_deleting_model_cascades_aggregate_rows(store: Store) -> None:
    store.create_control("light", 2, None)
    store.mutate_aggregates("light", "weekday", [220], lambda _q, _b: None)

    with psycopg.connect(store.database_url) as connection:
        connection.execute(
            "DELETE FROM models WHERE control_id = %s AND model_id = %s",
            ("light", "weekday"),
        )
        aggregates = connection.execute("SELECT COUNT(*) FROM aggregates").fetchone()

    assert aggregates == (0,)
