"""Canonical packed aggregate blob layout."""

import struct
from collections.abc import Iterable, Iterator

BUCKETS_PER_WEEK = 2016
CLOCK_COUNT = 5
GROUP_SIZE = BUCKETS_PER_WEEK * CLOCK_COUNT
MIN_STATES = 2
MAX_STATES = 10
U64_MAX = (1 << 64) - 1
_U64 = struct.Struct("<Q")


class BlobError(ValueError):
    """Raised when packed aggregate data violates its canonical shape."""


def validate_num_states(num_states: int) -> None:
    if not MIN_STATES <= num_states <= MAX_STATES:
        raise BlobError(f"num_states must be between {MIN_STATES} and {MAX_STATES}")


def value_count(num_states: int) -> int:
    validate_num_states(num_states)
    return num_states * num_states * GROUP_SIZE


def byte_length(num_states: int) -> int:
    return value_count(num_states) * _U64.size


def hold_index(state: int, clock: int, bucket: int, num_states: int) -> int:
    validate_num_states(num_states)
    _validate_state(state, num_states)
    _validate_clock_bucket(clock, bucket)
    return state * GROUP_SIZE + clock * BUCKETS_PER_WEEK + bucket


def transition_index(
    from_state: int,
    to_state: int,
    clock: int,
    bucket: int,
    num_states: int,
) -> int:
    validate_num_states(num_states)
    _validate_state(from_state, num_states)
    _validate_state(to_state, num_states)
    _validate_clock_bucket(clock, bucket)
    if from_state == to_state:
        raise BlobError("self transitions have no storage slot")

    destination_offset = to_state if to_state < from_state else to_state - 1
    transition_group = from_state * (num_states - 1) + destination_offset
    return (
        num_states * GROUP_SIZE + transition_group * GROUP_SIZE + clock * BUCKETS_PER_WEEK + bucket
    )


class AggregateBlob:
    """Mutable semantic access to one canonical packed blob."""

    def __init__(self, num_states: int, data: bytes | bytearray | None = None) -> None:
        self.num_states = num_states
        expected_length = byte_length(num_states)
        if data is None:
            self._data = bytearray(expected_length)
        elif len(data) != expected_length:
            raise BlobError(f"invalid blob length: got {len(data)}, expected {expected_length}")
        else:
            self._data = bytearray(data)

    def to_bytes(self) -> bytes:
        return bytes(self._data)

    def get(self, index: int) -> int:
        self._validate_index(index)
        return int(_U64.unpack_from(self._data, index * _U64.size)[0])

    def set(self, index: int, value: int) -> None:
        self._validate_index(index)
        if not 0 <= value <= U64_MAX:
            raise BlobError("value must fit in an unsigned 64-bit integer")
        _U64.pack_into(self._data, index * _U64.size, value)

    def add_saturating(self, index: int, amount: int) -> int:
        if amount < 0:
            raise BlobError("counter increment must be non-negative")
        current = self.get(index)
        updated = min(U64_MAX, current + amount)
        self.set(index, updated)
        return updated

    def holding(self, state: int, clock: int, bucket: int) -> int:
        return self.get(hold_index(state, clock, bucket, self.num_states))

    def add_holding(self, state: int, clock: int, bucket: int, millis: int) -> int:
        return self.add_saturating(
            hold_index(state, clock, bucket, self.num_states),
            millis,
        )

    def transition(self, from_state: int, to_state: int, clock: int, bucket: int) -> int:
        return self.get(transition_index(from_state, to_state, clock, bucket, self.num_states))

    def add_transition(
        self,
        from_state: int,
        to_state: int,
        clock: int,
        bucket: int,
        count: int = 1,
    ) -> int:
        return self.add_saturating(
            transition_index(from_state, to_state, clock, bucket, self.num_states),
            count,
        )

    def iter_values(self) -> Iterator[int]:
        for offset in range(0, len(self._data), _U64.size):
            yield _U64.unpack_from(self._data, offset)[0]

    def _validate_index(self, index: int) -> None:
        if not 0 <= index < value_count(self.num_states):
            raise BlobError("blob value index out of range")


def iter_merged_values(blobs: Iterable[AggregateBlob], num_states: int) -> Iterator[int]:
    """Yield cell-wise Python-integer sums without unsigned overflow."""

    validate_num_states(num_states)
    iterators: list[Iterator[int]] = []
    for blob in blobs:
        if blob.num_states != num_states:
            raise BlobError("cannot merge blobs with different state counts")
        iterators.append(blob.iter_values())

    for _ in range(value_count(num_states)):
        yield sum(next(iterator) for iterator in iterators)


def _validate_state(state: int, num_states: int) -> None:
    if not 0 <= state < num_states:
        raise BlobError("state index out of range")


def _validate_clock_bucket(clock: int, bucket: int) -> None:
    if not 0 <= clock < CLOCK_COUNT:
        raise BlobError("clock index out of range")
    if not 0 <= bucket < BUCKETS_PER_WEEK:
        raise BlobError("bucket index out of range")
