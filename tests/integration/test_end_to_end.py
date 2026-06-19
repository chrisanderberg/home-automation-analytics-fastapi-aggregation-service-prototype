"""End-to-end production contract scenario."""

import csv
import io
from pathlib import Path

from fastapi.testclient import TestClient

from aggregation_service.config import Settings
from aggregation_service.main import create_app


def test_control_ingest_and_cross_quarter_export(tmp_path: Path) -> None:
    app = create_app(
        Settings(
            db_path=tmp_path / "service.sqlite",
            timezone="UTC",
            latitude=37.7749,
            longitude=-122.4194,
        )
    )

    with TestClient(app) as client:
        assert (
            client.post(
                "/controls",
                json={
                    "controlId": "light",
                    "numStates": 2,
                    "stateLabels": ["off", "on"],
                },
            ).status_code
            == 201
        )
        assert (
            client.post(
                "/holding-intervals/light/weekday",
                json={
                    "state": 1,
                    "startTime": "2025-03-31T23:59:00.000Z",
                    "endTime": "2025-04-01T00:01:00.000Z",
                },
            ).status_code
            == 204
        )
        assert (
            client.post(
                "/transitions/light/weekday",
                json={
                    "fromState": 0,
                    "toState": 1,
                    "timestamp": "2025-04-01T00:00:30.000Z",
                },
            ).status_code
            == 204
        )

        all_response = client.get("/data/light/weekday/data.csv")
        q1_response = client.get(
            "/data/light/weekday/data.csv?start-quarter=2025-Q1&end-quarter=2025-Q1"
        )
        q2_response = client.get(
            "/data/light/weekday/data.csv?start-quarter=2025-Q2&end-quarter=2025-Q2"
        )

    assert all_response.status_code == 200
    assert q1_response.status_code == 200
    assert q2_response.status_code == 200
    all_rows = list(csv.reader(io.StringIO(all_response.text)))
    q1_rows = list(csv.reader(io.StringIO(q1_response.text)))
    q2_rows = list(csv.reader(io.StringIO(q2_response.text)))

    assert len(all_rows) == 10_081
    monday_last = 1 + 287
    tuesday_first = 1 + 288
    assert q1_rows[monday_last][3] == "60000"
    assert q2_rows[tuesday_first][3:] == ["60000", "1", "0"]
    assert all_rows[monday_last][3] == "60000"
    assert all_rows[tuesday_first][3:] == ["60000", "1", "0"]
