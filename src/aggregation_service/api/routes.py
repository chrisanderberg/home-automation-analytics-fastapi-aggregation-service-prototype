"""Create-control and ingest HTTP routes."""

from typing import Annotated, cast
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field

from aggregation_service.config import Settings
from aggregation_service.services.holding import ClockLocation, HoldingService
from aggregation_service.services.transition import TransitionService
from aggregation_service.storage import Store

router = APIRouter()


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateControlRequest(StrictModel):
    control_id: str = Field(alias="controlId", min_length=1)
    num_states: int = Field(alias="numStates", ge=2, le=10)
    state_labels: list[str] | None = Field(default=None, alias="stateLabels")


class HoldingRequest(StrictModel):
    state: int
    start_time: str = Field(alias="startTime")
    end_time: str = Field(alias="endTime")


class TransitionRequest(StrictModel):
    from_state: int = Field(alias="fromState")
    to_state: int = Field(alias="toState")
    timestamp: str


def get_store(request: Request) -> Store:
    return cast(Store, request.app.state.store)


def get_settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


StoreDependency = Annotated[Store, Depends(get_store)]
SettingsDependency = Annotated[Settings, Depends(get_settings)]


@router.post("/controls", status_code=status.HTTP_201_CREATED)
def create_control(body: CreateControlRequest, store: StoreDependency) -> dict[str, object]:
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
    service = TransitionService(store, _location(settings))
    service.ingest(
        control_id,
        model_id,
        body.from_state,
        body.to_state,
        body.timestamp,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _location(settings: Settings) -> ClockLocation:
    return ClockLocation(
        ZoneInfo(settings.timezone),
        settings.latitude,
        settings.longitude,
    )
