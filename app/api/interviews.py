from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from app.api.local_time import UtcOffsetMinutes
from app.models.common import MongoDate, PyObjectId
from app.models.interview import Interview
from app.services import interviews
from app.services.interviews import InterviewDetail

router = APIRouter(prefix="/interviews", tags=["interviews"])


class InterviewCreate(BaseModel):
    company: str = Field(min_length=1)
    round_date: MongoDate
    jd_text: str


class InterviewUpdate(BaseModel):
    company: str | None = None
    round_date: MongoDate | None = None
    jd_text: str | None = None


@router.get("")
async def list_interviews(utc_offset_minutes: UtcOffsetMinutes = 0) -> list[Interview]:
    return await interviews.list_interviews(utc_offset_minutes)


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_interview(body: InterviewCreate) -> Interview:
    return await interviews.create_interview(body.company, body.round_date, body.jd_text)


@router.get("/{interview_id}")
async def get_interview(interview_id: PyObjectId) -> InterviewDetail:
    return await interviews.get_interview_detail(interview_id)


@router.patch("/{interview_id}")
async def update_interview(interview_id: PyObjectId, body: InterviewUpdate) -> Interview:
    return await interviews.update_interview(interview_id, body.model_dump(exclude_unset=True))


@router.delete("/{interview_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_interview(interview_id: PyObjectId) -> None:
    await interviews.delete_interview(interview_id)
