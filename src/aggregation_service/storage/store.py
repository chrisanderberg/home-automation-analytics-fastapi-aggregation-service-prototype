"""Transactional repositories for controls, models, and aggregate blobs."""

import json
import sqlite3
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from aggregation_service.domain.blob import AggregateBlob, BlobError
from aggregation_service.storage.errors import (
    DuplicateControlError,
    StorageIntegrityError,
    UnknownControlError,
    UnknownModelError,
)
from aggregation_service.storage.schema import initialize_schema

BlobUpdater = Callable[[int, AggregateBlob], None]


@dataclass(frozen=True)
class Control:
    """Validated control metadata needed to interpret aggregate blobs."""

    control_id: str
    num_states: int
    state_labels: tuple[str, ...] | None


class Store:
    """Own SQLite connection policy and canonical aggregate transactions."""

    def __init__(
        self,
        path: Path,
        *,
        busy_retries: int = 3,
        retry_delay_seconds: float = 0.01,
    ) -> None:
        """Configure one canonical database and its bounded lock retry policy."""

        self.path = path
        self.busy_retries = busy_retries
        self.retry_delay_seconds = retry_delay_seconds

    def initialize(self) -> None:
        """Prepare the database location and canonical schema for service use."""

        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as connection:
            initialize_schema(connection)

    def create_control(
        self,
        control_id: str,
        num_states: int,
        state_labels: Sequence[str] | None,
    ) -> Control:
        """Persist a new control without permitting implicit metadata updates."""

        labels = _validate_control(control_id, num_states, state_labels)
        # Labels are optional display metadata. JSON keeps their ordered list in
        # the settled three-table schema without affecting blob interpretation.
        encoded_labels = json.dumps(labels) if labels is not None else None
        try:
            with self.transaction() as connection:
                connection.execute(
                    """
                    INSERT INTO controls (control_id, num_states, state_labels)
                    VALUES (?, ?, ?)
                    """,
                    (control_id, num_states, encoded_labels),
                )
        except sqlite3.IntegrityError as exc:
            raise DuplicateControlError(f"control already exists: {control_id}") from exc
        return Control(control_id, num_states, labels)

    def get_control(self, control_id: str) -> Control:
        """Return validated metadata for a known control."""

        with self._connection() as connection:
            row = connection.execute(
                """
                SELECT control_id, num_states, state_labels
                FROM controls
                WHERE control_id = ?
                """,
                (control_id,),
            ).fetchone()
        if row is None:
            raise UnknownControlError(f"unknown control: {control_id}")
        return _decode_control(row)

    def model_exists(self, control_id: str, model_id: str) -> bool:
        """Report whether successful ingest has registered a model partition."""

        with self._connection() as connection:
            row = connection.execute(
                """
                SELECT 1
                FROM models
                WHERE control_id = ? AND model_id = ?
                """,
                (control_id, model_id),
            ).fetchone()
        return row is not None

    def list_aggregates(
        self,
        control_id: str,
        model_id: str,
        start_quarter: int | None = None,
        end_quarter: int | None = None,
    ) -> list[tuple[int, AggregateBlob]]:
        """Read and validate the selected quarter blobs in chronological order."""

        control = self.get_control(control_id)
        if not self.model_exists(control_id, model_id):
            raise UnknownModelError(f"unknown model: {control_id}/{model_id}")

        # Build one bounded query so SQLite filters seasonal rows before packed
        # bytes are loaded and validated in Python.
        clauses = ["control_id = ?", "model_id = ?"]
        parameters: list[object] = [control_id, model_id]
        if start_quarter is not None:
            clauses.append("quarter_index >= ?")
            parameters.append(start_quarter)
        if end_quarter is not None:
            clauses.append("quarter_index <= ?")
            parameters.append(end_quarter)

        query = f"""
            SELECT quarter_index, blob
            FROM aggregates
            WHERE {" AND ".join(clauses)}
            ORDER BY quarter_index
        """
        with self._connection() as connection:
            rows = connection.execute(query, parameters).fetchall()

        # Decoding at the storage boundary ensures corrupt bytes never reach
        # services as apparently valid aggregate objects.
        aggregates: list[tuple[int, AggregateBlob]] = []
        for quarter_index, packed in rows:
            aggregates.append(
                (
                    int(quarter_index),
                    _decode_blob(control, bytes(packed)),
                )
            )
        return aggregates

    def mutate_aggregates(
        self,
        control_id: str,
        model_id: str,
        quarter_indices: Sequence[int],
        updater: BlobUpdater,
    ) -> None:
        """Apply one request's blob changes and model registration atomically.

        This is an SQLite read-modify-write operation over packed blobs. The
        immediate transaction acquires write intent before reading, preventing
        two concurrent requests from reading the same old counter values and
        losing one update.
        """

        if not model_id or model_id != model_id.strip():
            raise ValueError("model_id must be a non-empty string")
        # De-duplication prevents an updater from being applied twice to the
        # same row; sorting gives every request a deterministic mutation order.
        quarters = sorted(set(quarter_indices))
        if not quarters:
            raise ValueError("at least one quarter is required")

        def operation() -> None:
            with self.transaction() as connection:
                control = self._get_control_in_transaction(connection, control_id)
                # Model registration is part of the same transaction as the
                # first aggregate update, so failed ingest leaves no model row.
                connection.execute(
                    """
                    INSERT INTO models (control_id, model_id)
                    VALUES (?, ?)
                    ON CONFLICT (control_id, model_id) DO NOTHING
                    """,
                    (control_id, model_id),
                )
                for quarter_index in quarters:
                    # Create-on-demand keeps new seasonal windows sparse at the
                    # row level while each row retains the canonical dense blob.
                    zero_blob = AggregateBlob(control.num_states).to_bytes()
                    connection.execute(
                        """
                        INSERT INTO aggregates (control_id, model_id, quarter_index, blob)
                        VALUES (?, ?, ?, ?)
                        ON CONFLICT (control_id, model_id, quarter_index) DO NOTHING
                        """,
                        (control_id, model_id, quarter_index, zero_blob),
                    )
                    row = connection.execute(
                        """
                        SELECT blob
                        FROM aggregates
                        WHERE control_id = ? AND model_id = ? AND quarter_index = ?
                        """,
                        (control_id, model_id, quarter_index),
                    ).fetchone()
                    if row is None:
                        raise StorageIntegrityError("aggregate disappeared during mutation")
                    blob = _decode_blob(control, bytes(row[0]))
                    # Domain services mutate a validated in-memory blob; the
                    # complete bytes replace the row before this transaction commits.
                    updater(quarter_index, blob)
                    connection.execute(
                        """
                        UPDATE aggregates
                        SET blob = ?
                        WHERE control_id = ? AND model_id = ? AND quarter_index = ?
                        """,
                        (blob.to_bytes(), control_id, model_id, quarter_index),
                    )

        self._retry_locked(operation)

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Own an immediate-write transaction that commits or rolls back as a unit.

        ``BEGIN IMMEDIATE`` serializes writers at transaction start rather than
        allowing a later lock upgrade to fail midway through a blob mutation.
        """

        connection = self._open_connection()
        try:
            connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        """Provide a short-lived read connection with canonical SQLite settings."""

        connection = self._open_connection()
        try:
            yield connection
        finally:
            connection.close()

    def _open_connection(self) -> sqlite3.Connection:
        """Open SQLite with foreign keys and a bounded native lock wait."""

        connection = sqlite3.connect(self.path, timeout=1)
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _get_control_in_transaction(
        self,
        connection: sqlite3.Connection,
        control_id: str,
    ) -> Control:
        """Read control metadata inside the caller's write transaction."""

        row = connection.execute(
            """
            SELECT control_id, num_states, state_labels
            FROM controls
            WHERE control_id = ?
            """,
            (control_id,),
        ).fetchone()
        if row is None:
            raise UnknownControlError(f"unknown control: {control_id}")
        return _decode_control(row)

    def _retry_locked(self, operation: Callable[[], None]) -> None:
        """Retry transient SQLite contention with a short linear backoff.

        Validation and integrity failures escape immediately; replaying those
        would hide deterministic problems rather than resolve contention.
        """

        for attempt in range(self.busy_retries + 1):
            try:
                operation()
                return
            except sqlite3.OperationalError as exc:
                if not _is_locked(exc) or attempt == self.busy_retries:
                    raise
                time.sleep(self.retry_delay_seconds * (attempt + 1))


def _validate_control(
    control_id: str,
    num_states: int,
    state_labels: Sequence[str] | None,
) -> tuple[str, ...] | None:
    """Validate metadata whose shape determines every aggregate blob."""

    AggregateBlob(num_states)
    if not control_id or control_id != control_id.strip():
        raise ValueError("control_id must be a non-empty string")
    if state_labels is None:
        return None
    labels = tuple(state_labels)
    if len(labels) != num_states:
        raise ValueError("state_labels must contain exactly num_states values")
    if any(not label or label != label.strip() for label in labels):
        raise ValueError("state labels must be non-empty strings")
    return labels


def _decode_control(row: tuple[object, ...]) -> Control:
    """Convert persisted metadata into a trustworthy domain value.

    SQLite stores labels as JSON text and cannot enforce their full shape.
    Revalidating on every read treats persisted data as an integrity boundary,
    including databases edited outside this service.
    """

    control_id = str(row[0])
    num_states = int(str(row[1]))
    raw_labels = row[2]
    labels: tuple[str, ...] | None = None
    # Both nullable and JSON-backed label forms ultimately pass through the
    # same metadata validator so callers receive one trustworthy `Control`.
    if raw_labels is not None:
        try:
            decoded = json.loads(str(raw_labels))
        except json.JSONDecodeError as exc:
            raise StorageIntegrityError("control state_labels contain malformed JSON") from exc
        if not isinstance(decoded, list) or not all(isinstance(label, str) for label in decoded):
            raise StorageIntegrityError("control state_labels must be a JSON string array")
        try:
            labels = _validate_control(control_id, num_states, decoded)
        except (BlobError, ValueError) as exc:
            raise StorageIntegrityError("control metadata violates the canonical shape") from exc
    else:
        try:
            _validate_control(control_id, num_states, None)
        except (BlobError, ValueError) as exc:
            raise StorageIntegrityError("control metadata violates the canonical shape") from exc
    return Control(control_id, num_states, labels)


def _decode_blob(control: Control, packed: bytes) -> AggregateBlob:
    """Reject persisted bytes that cannot represent the control's state layout."""

    try:
        return AggregateBlob(control.num_states, packed)
    except BlobError as exc:
        raise StorageIntegrityError(
            f"aggregate blob has invalid length for control {control.control_id}"
        ) from exc


def _is_locked(exc: sqlite3.OperationalError) -> bool:
    """Recognize the transient SQLite failures eligible for bounded retry."""

    message = str(exc).lower()
    return "locked" in message or "busy" in message
