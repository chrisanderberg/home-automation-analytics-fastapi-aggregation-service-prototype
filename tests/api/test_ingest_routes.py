"""Strict control and ingest API contract tests."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.support import app_client, create_control


@pytest.fixture
def client_and_app(tmp_path: Path) -> Iterator[tuple[TestClient, FastAPI]]:
    """Provide both the public client and app state for persistence assertions."""

    yield from app_client(tmp_path)


@pytest.fixture
def client(client_and_app: tuple[TestClient, FastAPI]) -> TestClient:
    """Provide the public HTTP surface to tests that need no app internals."""

    return client_and_app[0]


def test_create_control_is_create_only(client: TestClient) -> None:
    create_control(client, num_states=3, state_labels=["off", "dim", "bright"])

    response = client.post(
        "/controls",
        json={"controlId": "light", "numStates": 3},
    )

    assert response.status_code == 409


@pytest.mark.parametrize(
    "body",
    [
        {"controlId": "light", "numStates": 1},
        {"controlId": "light", "numStates": 2, "stateLabels": ["off"]},
        {"controlId": "light", "numStates": 2, "extra": True},
    ],
)
def test_control_validation_returns_400(client: TestClient, body: dict[str, object]) -> None:
    assert client.post("/controls", json=body).status_code == 400


def test_holding_route_commits_and_registers_model(
    client_and_app: tuple[TestClient, FastAPI],
) -> None:
    client, app = client_and_app
    create_control(client, num_states=3, state_labels=["off", "dim", "bright"])

    response = client.post(
        "/holding-intervals/light/weekday",
        json={
            "state": 1,
            "startTime": "2025-01-06T00:00:00.000Z",
            "endTime": "2025-01-06T00:05:00.000Z",
        },
    )

    assert response.status_code == 204
    assert response.content == b""
    assert app.state.store.model_exists("light", "weekday")


def test_transition_route_commits_and_registers_model(
    client_and_app: tuple[TestClient, FastAPI],
) -> None:
    client, app = client_and_app
    create_control(client, num_states=3, state_labels=["off", "dim", "bright"])

    response = client.post(
        "/transitions/light/weekday",
        json={
            "fromState": 0,
            "toState": 2,
            "timestamp": "2025-01-06T00:02:00.000Z",
        },
    )

    assert response.status_code == 204
    assert app.state.store.model_exists("light", "weekday")


@pytest.mark.parametrize(
    ("path", "body"),
    [
        (
            "/holding-intervals/light/weekday",
            {
                "state": 3,
                "startTime": "2025-01-06T00:00:00.000Z",
                "endTime": "2025-01-06T00:05:00.000Z",
            },
        ),
        (
            "/transitions/light/weekday",
            {
                "fromState": 1,
                "toState": 1,
                "timestamp": "2025-01-06T00:02:00.000Z",
            },
        ),
        (
            "/transitions/light/weekday",
            {
                "fromState": 0,
                "toState": 2,
                "timestamp": "2025-01-06T00:02:00Z",
            },
        ),
    ],
)
def test_invalid_ingest_returns_400_without_model(
    client_and_app: tuple[TestClient, FastAPI],
    path: str,
    body: dict[str, object],
) -> None:
    client, app = client_and_app
    create_control(client, num_states=3, state_labels=["off", "dim", "bright"])

    response = client.post(path, json=body)

    assert response.status_code == 400
    assert not app.state.store.model_exists("light", "weekday")


def test_unknown_control_returns_404(client: TestClient) -> None:
    response = client.post(
        "/transitions/missing/weekday",
        json={
            "fromState": 0,
            "toState": 1,
            "timestamp": "2025-01-06T00:02:00.000Z",
        },
    )

    assert response.status_code == 404


def test_malformed_json_returns_400(client: TestClient) -> None:
    response = client.post(
        "/controls",
        content=b'{"controlId":',
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 400


def test_route_inventory_contains_only_approved_business_routes(
    client_and_app: tuple[TestClient, FastAPI],
) -> None:
    _client, app = client_and_app
    paths = set(app.openapi()["paths"])

    assert paths == {
        "/controls",
        "/data/{control_id}/{model_id}/data.csv",
        "/holding-intervals/{control_id}/{model_id}",
        "/transitions/{control_id}/{model_id}",
    }
