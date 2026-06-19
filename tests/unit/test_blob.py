"""Canonical packed aggregate blob tests."""

import struct
from collections.abc import Callable

import pytest

from aggregation_service.domain.blob import (
    BUCKETS_PER_WEEK,
    CLOCK_COUNT,
    GROUP_SIZE,
    U64_MAX,
    AggregateBlob,
    BlobError,
    byte_length,
    hold_index,
    iter_merged_values,
    transition_index,
    value_count,
)


@pytest.mark.parametrize("num_states", range(2, 11))
def test_blob_shape_for_every_supported_state_count(num_states: int) -> None:
    blob = AggregateBlob(num_states)

    assert len(blob.to_bytes()) == num_states * num_states * GROUP_SIZE * 8
    assert byte_length(num_states) == value_count(num_states) * 8


def test_holding_index_goldens() -> None:
    assert hold_index(0, 0, 0, 3) == 0
    assert hold_index(1, 0, 0, 3) == GROUP_SIZE
    assert hold_index(2, 4, BUCKETS_PER_WEEK - 1, 3) == 3 * GROUP_SIZE - 1


def test_transition_index_goldens() -> None:
    base = 3 * GROUP_SIZE

    assert transition_index(0, 1, 0, 0, 3) == base
    assert transition_index(0, 2, 0, 0, 3) == base + GROUP_SIZE
    assert transition_index(1, 0, 0, 0, 3) == base + 2 * GROUP_SIZE
    assert transition_index(2, 1, 4, BUCKETS_PER_WEEK - 1, 3) == 9 * GROUP_SIZE - 1


@pytest.mark.parametrize("num_states", range(2, 11))
def test_all_semantic_cells_cover_blob_exactly_once(num_states: int) -> None:
    indexes: set[int] = set()

    for state in range(num_states):
        for clock in range(CLOCK_COUNT):
            for bucket in range(BUCKETS_PER_WEEK):
                indexes.add(hold_index(state, clock, bucket, num_states))

    for from_state in range(num_states):
        for to_state in range(num_states):
            if from_state == to_state:
                continue
            for clock in range(CLOCK_COUNT):
                for bucket in range(BUCKETS_PER_WEEK):
                    indexes.add(
                        transition_index(
                            from_state,
                            to_state,
                            clock,
                            bucket,
                            num_states,
                        )
                    )

    assert indexes == set(range(value_count(num_states)))


def test_little_endian_round_trip() -> None:
    blob = AggregateBlob(2)
    blob.set(0, 0x0102030405060708)

    assert blob.to_bytes()[:8] == b"\x08\x07\x06\x05\x04\x03\x02\x01"
    assert AggregateBlob(2, blob.to_bytes()).get(0) == 0x0102030405060708


def test_holding_and_transition_accessors_do_not_cross_talk() -> None:
    blob = AggregateBlob(3)
    blob.add_holding(1, 2, 17, 250)
    blob.add_transition(1, 2, 2, 17)

    assert blob.holding(1, 2, 17) == 250
    assert blob.transition(1, 2, 2, 17) == 1
    assert blob.holding(0, 2, 17) == 0
    assert blob.transition(2, 1, 2, 17) == 0


def test_updates_saturate_at_u64_max() -> None:
    blob = AggregateBlob(2)
    blob.set(0, U64_MAX - 2)

    assert blob.add_saturating(0, 10) == U64_MAX
    assert blob.get(0) == U64_MAX


def test_merge_uses_non_wrapping_python_integers() -> None:
    first = AggregateBlob(2)
    second = AggregateBlob(2)
    first.set(0, U64_MAX)
    second.set(0, 5)

    merged = iter_merged_values([first, second], 2)

    assert next(merged) == U64_MAX + 5


@pytest.mark.parametrize(
    "operation",
    [
        lambda: AggregateBlob(1),
        lambda: AggregateBlob(11),
        lambda: AggregateBlob(2, b"bad"),
        lambda: hold_index(-1, 0, 0, 2),
        lambda: hold_index(0, -1, 0, 2),
        lambda: hold_index(0, 0, BUCKETS_PER_WEEK, 2),
        lambda: transition_index(0, 0, 0, 0, 2),
        lambda: transition_index(0, 2, 0, 0, 2),
    ],
)
def test_invalid_shapes_and_indexes_are_rejected(operation: Callable[[], object]) -> None:
    with pytest.raises(BlobError):
        operation()


def test_set_rejects_values_outside_u64() -> None:
    blob = AggregateBlob(2)

    with pytest.raises(BlobError):
        blob.set(0, U64_MAX + 1)
    with pytest.raises(BlobError):
        blob.set(0, -1)


def test_bytes_are_compatible_with_struct_little_endian() -> None:
    blob = AggregateBlob(2)
    blob.add_transition(0, 1, 0, 0, 9)
    index = transition_index(0, 1, 0, 0, 2)

    assert struct.unpack_from("<Q", blob.to_bytes(), index * 8)[0] == 9
