"""Holding-interval validation and atomic aggregation."""

from contextlib import suppress
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from aggregation_service.domain.blob import AggregateBlob
from aggregation_service.domain.buckets import (
    BucketSpan,
    Clock,
    split_interval_local,
    split_interval_utc,
)
from aggregation_service.domain.quarters import split_by_utc_quarter
from aggregation_service.domain.solar import (
    UndefinedClockError,
    split_interval_apparent_solar,
    split_interval_mean_solar,
    split_interval_unequal_hours,
)
from aggregation_service.domain.timestamps import epoch_millis, parse_timestamp
from aggregation_service.storage import Store


@dataclass(frozen=True)
class ClockLocation:
    """Shared geographic context needed to project events onto all five clocks."""

    timezone: ZoneInfo
    latitude: float
    longitude: float


class HoldingService:
    """Turn one validated dwell interval into quarter-scoped holding counters."""

    def __init__(self, store: Store, location: ClockLocation) -> None:
        """Bind holding aggregation to one canonical store and clock context."""

        self.store = store
        self.location = location

    def ingest(
        self,
        control_id: str,
        model_id: str,
        state: int,
        start_time: str,
        end_time: str,
    ) -> None:
        """Record real elapsed time for every defined clock in one transaction."""

        # Validate the complete request before preparing any database mutation.
        start_ms = epoch_millis(parse_timestamp(start_time))
        end_ms = epoch_millis(parse_timestamp(end_time))
        if end_ms <= start_ms:
            raise ValueError("startTime must be before endTime")

        control = self.store.get_control(control_id)
        if not 0 <= state < control.num_states:
            raise ValueError("state index out of range")

        # Quarter ownership is established before clock bucketing because one
        # request may update several seasonal rows but must commit them together.
        quarter_spans = split_by_utc_quarter(start_ms, end_ms)
        # Precompute every clock allocation outside the write transaction. This
        # keeps lock time focused on applying already-valid counter changes.
        spans_by_quarter = {
            span.quarter_index: self._clock_spans(span.start_ms, span.end_ms)
            for span in quarter_spans
        }

        def update(quarter_index: int, blob: AggregateBlob) -> None:
            """Apply this quarter's precomputed clock spans to its packed blob."""

            for clock, spans in spans_by_quarter[quarter_index].items():
                for span in spans:
                    blob.add_holding(state, clock, span.bucket, span.millis)

        # The store invokes `update` for each quarter inside one atomic
        # read-modify-write transaction.
        self.store.mutate_aggregates(
            control_id,
            model_id,
            [span.quarter_index for span in quarter_spans],
            update,
        )

    def _clock_spans(self, start_ms: int, end_ms: int) -> dict[int, list[BucketSpan]]:
        """Describe how one quarter-local interval is distributed by each clock."""

        result: dict[int, list[BucketSpan]] = {
            Clock.UTC: split_interval_utc(start_ms, end_ms),
            Clock.LOCAL: split_interval_local(start_ms, end_ms, self.location.timezone),
            Clock.MEAN_SOLAR: split_interval_mean_solar(
                start_ms,
                end_ms,
                self.location.latitude,
                self.location.longitude,
            ),
            Clock.APPARENT_SOLAR: split_interval_apparent_solar(
                start_ms,
                end_ms,
                self.location.latitude,
                self.location.longitude,
            ),
        }
        # Polar day/night makes only unequal hours undefined. The other four
        # coordinate systems remain valid and still receive the observation.
        with suppress(UndefinedClockError):
            result[Clock.UNEQUAL_HOURS] = split_interval_unequal_hours(
                start_ms,
                end_ms,
                self.location.latitude,
                self.location.longitude,
            )
        return result
