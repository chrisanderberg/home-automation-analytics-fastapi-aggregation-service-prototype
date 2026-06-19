"""Small production-surface helpers that keep tests focused on their assertions."""

import csv
import io
from collections.abc import Iterator
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from aggregation_service.config import Settings
from aggregation_service.main import create_app


def app_client(tmp_path: Path) -> Iterator[tuple[TestClient, FastAPI]]:
    """Run the production app with complete settings and isolated storage."""

    app = create_app(
        Settings(
            db_path=tmp_path / "service.sqlite",
            timezone="UTC",
            latitude=37.7749,
            longitude=-122.4194,
        )
    )
    with TestClient(app) as client:
        yield client, app


def create_control(
    client: TestClient,
    *,
    control_id: str = "light",
    num_states: int = 2,
    state_labels: list[str] | None = None,
) -> None:
    """Create a control through the same HTTP contract used in production."""

    body: dict[str, object] = {"controlId": control_id, "numStates": num_states}
    if state_labels is not None:
        body["stateLabels"] = state_labels
    response = client.post("/controls", json=body)
    assert response.status_code == 201


def ingest_holding(
    client: TestClient,
    *,
    control_id: str = "light",
    model_id: str = "weekday",
    state: int = 1,
    start_time: str = "2025-01-06T00:00:00.000Z",
    end_time: str = "2025-01-06T00:05:00.000Z",
) -> None:
    """Record one holding interval through the production endpoint."""

    response = client.post(
        f"/holding-intervals/{control_id}/{model_id}",
        json={"state": state, "startTime": start_time, "endTime": end_time},
    )
    assert response.status_code == 204


def ingest_transition(
    client: TestClient,
    *,
    control_id: str = "light",
    model_id: str = "weekday",
    from_state: int = 0,
    to_state: int = 1,
    timestamp: str = "2025-01-06T00:02:00.000Z",
) -> None:
    """Record one user transition through the production endpoint."""

    response = client.post(
        f"/transitions/{control_id}/{model_id}",
        json={"fromState": from_state, "toState": to_state, "timestamp": timestamp},
    )
    assert response.status_code == 204


def csv_rows(response_text: str) -> list[list[str]]:
    """Parse a CSV response into cells that tests can address directly."""

    return list(csv.reader(io.StringIO(response_text)))
