"""Create-control and ingest HTTP routes."""

from typing import Annotated, cast
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field

from aggregation_service.config import Settings
from aggregation_service.domain.quarters import parse_quarter
from aggregation_service.services.export import ExportService
from aggregation_service.services.holding import ClockLocation, HoldingService
from aggregation_service.services.transition import TransitionService
from aggregation_service.storage import Store

router = APIRouter()


class StrictModel(BaseModel):
    """Base request contract that rejects fields outside the public schema."""

    model_config = ConfigDict(extra="forbid")


class CreateControlRequest(StrictModel):
    """Public metadata required to create one discrete control."""

    control_id: str = Field(alias="controlId", min_length=1)
    num_states: int = Field(alias="numStates", ge=2, le=10)
    state_labels: list[str] | None = Field(default=None, alias="stateLabels")


class HoldingRequest(StrictModel):
    """One observed interval during which a control stayed in a state."""

    state: int
    start_time: str = Field(alias="startTime")
    end_time: str = Field(alias="endTime")


class TransitionRequest(StrictModel):
    """One user-initiated directed change between control states."""

    from_state: int = Field(alias="fromState")
    to_state: int = Field(alias="toState")
    timestamp: str


def get_store(request: Request) -> Store:
    """Provide the process-owned canonical store to an HTTP handler."""

    return cast(Store, request.app.state.store)


def get_settings(request: Request) -> Settings:
    """Provide validated clock and database configuration to a handler."""

    return cast(Settings, request.app.state.settings)


StoreDependency = Annotated[Store, Depends(get_store)]
SettingsDependency = Annotated[Settings, Depends(get_settings)]


@router.post("/controls", status_code=status.HTTP_201_CREATED)
def create_control(body: CreateControlRequest, store: StoreDependency) -> dict[str, object]:
    """Register a new control and return its canonical metadata."""

    control = store.create_control(
        body.control_id,
        body.num_states,
        body.state_labels,
    )
    return {
        "controlId": control.control_id,
        "numStates": control.num_states,
        "stateLabels": list(control.state_labels) if control.state_labels is not None else None,
    }


@router.post(
    "/holding-intervals/{control_id}/{model_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def ingest_holding(
    control_id: str,
    model_id: str,
    body: HoldingRequest,
    store: StoreDependency,
    settings: SettingsDependency,
) -> Response:
    """Accept one holding interval only after its aggregate update commits."""

    service = HoldingService(store, _location(settings))
    service.ingest(
        control_id,
        model_id,
        body.state,
        body.start_time,
        body.end_time,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/transitions/{control_id}/{model_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def ingest_transition(
    control_id: str,
    model_id: str,
    body: TransitionRequest,
    store: StoreDependency,
    settings: SettingsDependency,
) -> Response:
    """Accept one user transition only after its aggregate update commits."""

    service = TransitionService(store, _location(settings))
    service.ingest(
        control_id,
        model_id,
        body.from_state,
        body.to_state,
        body.timestamp,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/data/{control_id}/{model_id}/data.csv")
def export_data(
    control_id: str,
    model_id: str,
    store: StoreDependency,
    start_quarter: Annotated[str | None, Query(alias="start-quarter")] = None,
    end_quarter: Annotated[str | None, Query(alias="end-quarter")] = None,
) -> PlainTextResponse:
    """Return the reporting contract as one dense, quarter-merged CSV file."""

    # Keep quarter syntax at the HTTP boundary; the export service receives the
    # sortable indexes used by storage and has no knowledge of query strings.
    parsed_start = parse_quarter(start_quarter) if start_quarter is not None else None
    parsed_end = parse_quarter(end_quarter) if end_quarter is not None else None
    exported = ExportService(store).export(
        control_id,
        model_id,
        parsed_start,
        parsed_end,
    )
    return PlainTextResponse(
        exported.content,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{exported.filename}"'},
    )


def _location(settings: Settings) -> ClockLocation:
    """Translate process settings into the clock projection context."""

    return ClockLocation(
        ZoneInfo(settings.timezone),
        settings.latitude,
        settings.longitude,
    )
