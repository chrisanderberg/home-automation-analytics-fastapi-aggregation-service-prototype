"""Transactional PostgreSQL repositories for canonical aggregate blobs."""

import json
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from psycopg import Connection
from psycopg.errors import DeadlockDetected, SerializationFailure, UniqueViolation
from psycopg_pool import ConnectionPool

from aggregation_service.domain.blob import AggregateBlob, BlobError
from aggregation_service.storage.errors import (
    DuplicateControlError,
    StorageIntegrityError,
    UnknownControlError,
    UnknownModelError,
)

BlobUpdater = Callable[[int, AggregateBlob], None]
TransientDatabaseError = (DeadlockDetected, SerializationFailure)


@dataclass(frozen=True)
class Control:
    """Validated control metadata needed to interpret aggregate blobs."""

    control_id: str
    num_states: int
    state_labels: tuple[str, ...] | None


class Store:
    """Own the PostgreSQL pool and canonical aggregate transactions."""

    def __init__(
        self,
        database_url: str,
        *,
        pool_min_size: int = 1,
        pool_max_size: int = 10,
        pool_timeout_seconds: float = 5,
        transaction_retries: int = 3,
        retry_delay_seconds: float = 0.01,
    ) -> None:
        """Configure one bounded pool and its transient transaction retry policy."""

        self.database_url = database_url.replace("postgresql+psycopg://", "postgresql://", 1)
        self.transaction_retries = transaction_retries
        self.retry_delay_seconds = retry_delay_seconds
        self._pool = ConnectionPool(
            conninfo=self.database_url,
            min_size=pool_min_size,
            max_size=pool_max_size,
            timeout=pool_timeout_seconds,
            open=False,
        )

    def initialize(self) -> None:
        """Open the pool and verify that migrations prepared the database."""

        self._pool.open(wait=True)
        try:
            with self._connection() as connection:
                row = connection.execute(
                    """
                    SELECT
                      to_regclass('public.controls'),
                      to_regclass('public.models'),
                      to_regclass('public.aggregates')
                    """
                ).fetchone()
            if row is None or any(table is None for table in row):
                raise RuntimeError("database schema is not migrated; run alembic upgrade head")
        except Exception:
            self.close()
            raise

    def close(self) -> None:
        """Release every pooled connection."""

        self._pool.close()

    def create_control(
        self,
        control_id: str,
        num_states: int,
        state_labels: Sequence[str] | None,
    ) -> Control:
        """Persist a new control without permitting implicit metadata updates."""

        labels = _validate_control(control_id, num_states, state_labels)
        encoded_labels = json.dumps(labels) if labels is not None else None
        try:
            with self.transaction() as connection:
                connection.execute(
                    """
                    INSERT INTO controls (control_id, num_states, state_labels)
                    VALUES (%s, %s, %s)
                    """,
                    (control_id, num_states, encoded_labels),
                )
        except UniqueViolation as exc:
            raise DuplicateControlError(f"control already exists: {control_id}") from exc
        return Control(control_id, num_states, labels)

    def get_control(self, control_id: str) -> Control:
        """Return validated metadata for a known control."""

        with self._connection() as connection:
            row = connection.execute(
                """
                SELECT control_id, num_states, state_labels
                FROM controls
                WHERE control_id = %s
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
                WHERE control_id = %s AND model_id = %s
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
        """Read and validate selected quarter blobs in chronological order."""

        control = self.get_control(control_id)
        if not self.model_exists(control_id, model_id):
            raise UnknownModelError(f"unknown model: {control_id}/{model_id}")

        clauses = ["control_id = %s", "model_id = %s"]
        parameters: list[object] = [control_id, model_id]
        if start_quarter is not None:
            clauses.append("quarter_index >= %s")
            parameters.append(start_quarter)
        if end_quarter is not None:
            clauses.append("quarter_index <= %s")
            parameters.append(end_quarter)

        query = f"""
            SELECT quarter_index, blob
            FROM aggregates
            WHERE {" AND ".join(clauses)}
            ORDER BY quarter_index
        """
        with self._connection() as connection:
            rows = connection.execute(query, parameters).fetchall()

        return [
            (int(quarter_index), _decode_blob(control, bytes(packed)))
            for quarter_index, packed in rows
        ]

    def mutate_aggregates(
        self,
        control_id: str,
        model_id: str,
        quarter_indices: Sequence[int],
        updater: BlobUpdater,
    ) -> None:
        """Apply one request's blob changes and model registration atomically."""

        if not model_id or model_id != model_id.strip():
            raise ValueError("model_id must be a non-empty string")
        quarters = sorted(set(quarter_indices))
        if not quarters:
            raise ValueError("at least one quarter is required")

        def operation() -> None:
            with self.transaction() as connection:
                control = self._get_control_in_transaction(connection, control_id)
                connection.execute(
                    """
                    INSERT INTO models (control_id, model_id)
                    VALUES (%s, %s)
                    ON CONFLICT (control_id, model_id) DO NOTHING
                    """,
                    (control_id, model_id),
                )
                for quarter_index in quarters:
                    zero_blob = AggregateBlob(control.num_states).to_bytes()
                    connection.execute(
                        """
                        INSERT INTO aggregates (control_id, model_id, quarter_index, blob)
                        VALUES (%s, %s, %s, %s)
                        ON CONFLICT (control_id, model_id, quarter_index) DO NOTHING
                        """,
                        (control_id, model_id, quarter_index, zero_blob),
                    )
                    row = connection.execute(
                        """
                        SELECT blob
                        FROM aggregates
                        WHERE control_id = %s AND model_id = %s AND quarter_index = %s
                        FOR UPDATE
                        """,
                        (control_id, model_id, quarter_index),
                    ).fetchone()
                    if row is None:
                        raise StorageIntegrityError("aggregate disappeared during mutation")
                    blob = _decode_blob(control, bytes(row[0]))
                    updater(quarter_index, blob)
                    connection.execute(
                        """
                        UPDATE aggregates
                        SET blob = %s
                        WHERE control_id = %s AND model_id = %s AND quarter_index = %s
                        """,
                        (blob.to_bytes(), control_id, model_id, quarter_index),
                    )

        self._retry_transaction(operation)

    @contextmanager
    def transaction(self) -> Iterator[Connection[Any]]:
        """Provide one pooled transaction that commits or rolls back as a unit."""

        with self._pool.connection() as connection, connection.transaction():
            yield connection

    @contextmanager
    def _connection(self) -> Iterator[Connection[Any]]:
        """Provide one short-lived pooled connection for reads."""

        with self._pool.connection() as connection:
            yield connection

    def _get_control_in_transaction(
        self,
        connection: Connection[Any],
        control_id: str,
    ) -> Control:
        row = connection.execute(
            """
            SELECT control_id, num_states, state_labels
            FROM controls
            WHERE control_id = %s
            """,
            (control_id,),
        ).fetchone()
        if row is None:
            raise UnknownControlError(f"unknown control: {control_id}")
        return _decode_control(row)

    def _retry_transaction(self, operation: Callable[[], None]) -> None:
        """Retry only complete transactions aborted by transient PostgreSQL errors."""

        for attempt in range(self.transaction_retries + 1):
            try:
                operation()
                return
            except TransientDatabaseError:
                if attempt == self.transaction_retries:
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


def _decode_control(row: Sequence[object]) -> Control:
    """Convert persisted metadata into a trustworthy domain value."""

    control_id = str(row[0])
    num_states = int(str(row[1]))
    raw_labels = row[2]
    labels: tuple[str, ...] | None = None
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
