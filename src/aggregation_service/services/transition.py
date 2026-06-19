"""User-transition validation and atomic aggregation."""

from contextlib import suppress

from aggregation_service.domain.blob import AggregateBlob
from aggregation_service.domain.buckets import (
    Clock,
    bucket_at_local,
    bucket_at_utc,
)
from aggregation_service.domain.quarters import quarter_index_at
from aggregation_service.domain.solar import (
    UndefinedClockError,
    bucket_at_apparent_solar,
    bucket_at_mean_solar,
    bucket_at_unequal_hours,
)
from aggregation_service.domain.timestamps import (
    epoch_millis,
    parse_timestamp,
)
from aggregation_service.services.holding import ClockLocation
from aggregation_service.storage import Store


class TransitionService:
    """Place one user correction into its quarter and five clock buckets."""

    def __init__(self, store: Store, location: ClockLocation) -> None:
        """Bind transition aggregation to one canonical store and clock context."""

        self.store = store
        self.location = location

    def ingest(
        self,
        control_id: str,
        model_id: str,
        from_state: int,
        to_state: int,
        timestamp: str,
    ) -> None:
        """Record one directed user transition for every clock where it is defined."""

        # Resolve and validate the event completely before opening a write transaction.
        timestamp_ms = epoch_millis(parse_timestamp(timestamp))
        control = self.store.get_control(control_id)
        if not 0 <= from_state < control.num_states:
            raise ValueError("fromState index out of range")
        if not 0 <= to_state < control.num_states:
            raise ValueError("toState index out of range")
        if from_state == to_state:
            raise ValueError("self transitions are not allowed")

        # A transition occupies one bucket per clock because it represents an
        # instant rather than an elapsed interval.
        buckets = {
            Clock.UTC: bucket_at_utc(timestamp_ms),
            Clock.LOCAL: bucket_at_local(timestamp_ms, self.location.timezone),
            Clock.MEAN_SOLAR: bucket_at_mean_solar(
                timestamp_ms,
                self.location.latitude,
                self.location.longitude,
            ),
            Clock.APPARENT_SOLAR: bucket_at_apparent_solar(
                timestamp_ms,
                self.location.latitude,
                self.location.longitude,
            ),
        }
        # As with holding intervals, polar conditions skip only unequal hours;
        # they do not discard an otherwise valid user correction.
        with suppress(UndefinedClockError):
            buckets[Clock.UNEQUAL_HOURS] = bucket_at_unequal_hours(
                timestamp_ms,
                self.location.latitude,
                self.location.longitude,
            )

        quarter_index = quarter_index_at(timestamp_ms)

        def update(_quarter_index: int, blob: AggregateBlob) -> None:
            """Increment the directed transition cell selected for each clock."""

            for clock, bucket in buckets.items():
                blob.add_transition(from_state, to_state, clock, bucket)

        # One instant belongs to exactly one UTC quarter, but model registration
        # and all clock increments still commit together.
        self.store.mutate_aggregates(
            control_id,
            model_id,
            [quarter_index],
            update,
        )
