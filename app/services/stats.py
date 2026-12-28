from datetime import UTC, date, datetime, timedelta

from pydantic import BaseModel

from app.algorithms.consistency import DAYS, worked_days
from app.models.work_session import WorkSession


class ConsistencyDay(BaseModel):
    date: date
    worked: bool


class Consistency(BaseModel):
    # Oldest first, ending today.
    days: list[ConsistencyDay]
    # Days worked out of the last 7, 0 to 1.
    score: float


async def get_consistency(utc_offset_minutes: int) -> Consistency:
    now = datetime.now(UTC)
    # A day of slack covers the offset, which can put "7 days ago" up to 14 hours further back.
    recent = await WorkSession.find({"logged_at": {"$gte": now - timedelta(days=DAYS + 1)}})
    days = [
        ConsistencyDay(date=day, worked=worked)
        for day, worked in worked_days(recent, now, utc_offset_minutes)
    ]
    return Consistency(days=days, score=sum(day.worked for day in days) / DAYS)
