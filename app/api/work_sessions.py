from typing import Annotated

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from app.api.local_time import UtcOffsetMinutes
from app.models.common import PyObjectId
from app.models.node import Focus, TimeDriftReason
from app.models.work_session import WorkSession, WorkSessionOutcome
from app.services import work_sessions
from app.services.work_sessions import ActiveWorkSession

router = APIRouter(prefix="/work-sessions", tags=["work sessions"])

Minutes = Annotated[int, Field(ge=0)]


class WorkSessionStart(BaseModel):
    node_id: PyObjectId
    focus_at_start: Focus
    suggestion_id: PyObjectId | None = None


# minutes defaults to the timer's elapsed time; send it to correct that.
class WorkSessionEnd(BaseModel):
    outcome: WorkSessionOutcome
    minutes: Minutes | None = None
    note: str = ""
    time_drift_reason: TimeDriftReason | None = None


class WorkSessionLog(BaseModel):
    node_id: PyObjectId
    minutes: Minutes
    outcome: WorkSessionOutcome
    note: str = ""
    time_drift_reason: TimeDriftReason | None = None


# Lets the app return to a running timer after a reload.
@router.get("/active")
async def get_active_work_session() -> ActiveWorkSession | None:
    return await work_sessions.get_active_work_session()


@router.post("/start", status_code=status.HTTP_201_CREATED)
async def start_work_session(
    body: WorkSessionStart, utc_offset_minutes: UtcOffsetMinutes = 0
) -> WorkSession:
    return await work_sessions.start_work_session(
        body.node_id, body.focus_at_start, body.suggestion_id, utc_offset_minutes
    )


@router.post("/{work_session_id}/end")
async def end_work_session(work_session_id: PyObjectId, body: WorkSessionEnd) -> WorkSession:
    return await work_sessions.end_work_session(
        work_session_id, body.outcome, body.minutes, body.note, body.time_drift_reason
    )


@router.post("/log", status_code=status.HTTP_201_CREATED)
async def log_work_session(body: WorkSessionLog) -> WorkSession:
    return await work_sessions.log_work_session(
        body.node_id, body.minutes, body.outcome, body.note, body.time_drift_reason
    )
