"""Merged dense CSV API tests."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.support import (
    app_client,
    create_control,
    csv_rows,
    ingest_holding,
    ingest_transition,
)


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    """Provide the production app with isolated canonical storage."""

    for result, _app in app_client(tmp_path):
        yield result


def seed_control_and_model(client: TestClient) -> None:
    """Create the smallest dataset that exercises holding and transition export."""

    create_control(client)
    ingest_holding(client)
    ingest_transition(client)


def test_export_is_dense_and_has_canonical_header_order(client: TestClient) -> None:
    seed_control_and_model(client)

    response = client.get("/data/light/weekday/data.csv")
    parsed = csv_rows(response.text)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment;" in response.headers["content-disposition"]
    assert parsed[0] == [
        "clock",
        "tow_bucket",
        "state_0_holding_ms",
        "state_1_holding_ms",
        "transition_0_to_1_count",
        "transition_1_to_0_count",
    ]
    assert len(parsed) == 10_081
    assert parsed[1][:2] == ["utc", "Mon 00:00-00:05"]
    assert parsed[-1][:2] == ["unequal_hours", "Sun 23:55-24:00"]
    assert parsed[1][3:] == ["300000", "1", "0"]


def test_selected_quarters_are_merged_before_export(client: TestClient) -> None:
    seed_control_and_model(client)
    ingest_holding(
        client,
        start_time="2025-04-07T00:00:00.000Z",
        end_time="2025-04-07T00:05:00.000Z",
    )

    all_rows = csv_rows(client.get("/data/light/weekday/data.csv").text)
    first_rows = csv_rows(
        client.get("/data/light/weekday/data.csv?start-quarter=2025-Q1&end-quarter=2025-Q1").text
    )

    assert all_rows[1][3] == "600000"
    assert first_rows[1][3] == "300000"


def test_empty_valid_range_returns_dense_zero_rows(client: TestClient) -> None:
    seed_control_and_model(client)

    response = client.get("/data/light/weekday/data.csv?start-quarter=2030-Q1&end-quarter=2030-Q4")
    parsed = csv_rows(response.text)

    assert response.status_code == 200
    assert len(parsed) == 10_081
    assert set(parsed[1][2:]) == {"0"}


@pytest.mark.parametrize(
    "query",
    [
        "start-quarter=2025-Q0",
        "end-quarter=bad",
        "start-quarter=2025-Q4&end-quarter=2025-Q1",
    ],
)
def test_invalid_quarter_filters_return_400(client: TestClient, query: str) -> None:
    seed_control_and_model(client)

    assert client.get(f"/data/light/weekday/data.csv?{query}").status_code == 400


def test_unknown_control_and_model_return_404(client: TestClient) -> None:
    assert client.get("/data/missing/weekday/data.csv").status_code == 404
    assert client.post("/controls", json={"controlId": "light", "numStates": 2}).status_code == 201
    assert client.get("/data/light/missing/data.csv").status_code == 404
