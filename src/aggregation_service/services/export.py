"""Dense merged CSV export for reporting clients."""

import csv
import io
from dataclasses import dataclass

from aggregation_service.domain.buckets import CLOCK_SLUGS, Clock, bucket_label
from aggregation_service.storage import Store


@dataclass(frozen=True)
class CsvExport:
    """Complete downloadable CSV content and its suggested filename."""

    content: str
    filename: str


class ExportService:
    """Build the read-only reporting dataset from canonical aggregate blobs."""

    def __init__(self, store: Store) -> None:
        """Use the supplied canonical store as the only export data source."""

        self.store = store

    def export(
        self,
        control_id: str,
        model_id: str,
        start_quarter: int | None = None,
        end_quarter: int | None = None,
    ) -> CsvExport:
        """Merge the selected seasonal windows into the stable dense CSV shape."""

        if start_quarter is not None and end_quarter is not None and start_quarter > end_quarter:
            raise ValueError("start-quarter must not be after end-quarter")

        # Control metadata defines the dynamic CSV columns; selected blobs
        # provide the quarter-scoped values to merge into those columns.
        control = self.store.get_control(control_id)
        aggregates = self.store.list_aggregates(
            control_id,
            model_id,
            start_quarter,
            end_quarter,
        )
        blobs = [blob for _quarter, blob in aggregates]

        output = io.StringIO(newline="")
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(self._header(control.num_states))

        # Dense output is deliberate: every export has the same clock/bucket
        # rows, including zeros, so reporting clients need no sparse-data join.
        for clock in Clock:
            for bucket in range(2016):
                # Each row is one clock coordinate and weekly bucket followed by
                # every holding series, then every directed transition series.
                row: list[str | int] = [CLOCK_SLUGS[clock], bucket_label(bucket)]
                # Python integers keep cross-quarter sums exact even when the
                # total exceeds the unsigned 64-bit format of one stored blob.
                row.extend(
                    sum(blob.holding(state, clock, bucket) for blob in blobs)
                    for state in range(control.num_states)
                )
                row.extend(
                    sum(blob.transition(from_state, to_state, clock, bucket) for blob in blobs)
                    for from_state in range(control.num_states)
                    for to_state in range(control.num_states)
                    if from_state != to_state
                )
                writer.writerow(row)

        return CsvExport(
            content=output.getvalue(),
            filename=f"{control_id}-{model_id}-data.csv",
        )

    @staticmethod
    def _header(num_states: int) -> list[str]:
        """Describe every holding and directed-transition series for a control.

        Holdings are ordered by state. Transitions are ordered by source state,
        then destination state with self transitions omitted, matching the
        semantic iteration order used for every data row.
        """

        columns = ["clock", "tow_bucket"]
        columns.extend(f"state_{state}_holding_ms" for state in range(num_states))
        columns.extend(
            f"transition_{from_state}_to_{to_state}_count"
            for from_state in range(num_states)
            for to_state in range(num_states)
            if from_state != to_state
        )
        return columns
