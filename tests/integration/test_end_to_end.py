"""End-to-end production contract scenario."""

from pathlib import Path

from tests.support import (
    app_client,
    create_control,
    csv_rows,
    ingest_holding,
    ingest_transition,
)


def test_control_ingest_and_cross_quarter_export(tmp_path: Path) -> None:
    for client, _app in app_client(tmp_path):
        create_control(client, state_labels=["off", "on"])
        ingest_holding(
            client,
            start_time="2025-03-31T23:59:00.000Z",
            end_time="2025-04-01T00:01:00.000Z",
        )
        ingest_transition(
            client,
            timestamp="2025-04-01T00:00:30.000Z",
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
    all_rows = csv_rows(all_response.text)
    q1_rows = csv_rows(q1_response.text)
    q2_rows = csv_rows(q2_response.text)

    assert len(all_rows) == 10_081
    monday_last = 1 + 287
    tuesday_first = 1 + 288
    assert q1_rows[monday_last][3] == "60000"
    assert q2_rows[tuesday_first][3:] == ["60000", "1", "0"]
    assert all_rows[monday_last][3] == "60000"
    assert all_rows[tuesday_first][3:] == ["60000", "1", "0"]
