from datetime import datetime
from enum import StrEnum
from typing import ClassVar, Self

from pydantic import BaseModel

from app.models.base import AppDBModel
from app.models.common import HourBucket, PyObjectId
from app.models.node import Focus


class WorkSessionOutcome(StrEnum):
    DONE = "done"
    PARTIAL = "partial"
    ABANDONED = "abandoned"


class WorkSessionTimer(BaseModel):
    started_at: datetime
    ended_at: datetime | None = None


# One sitting of work on a node, either timed or logged by hand afterwards.
class WorkSession(AppDBModel):
    COLLECTION: ClassVar[str] = "work_sessions"

    node_id: PyObjectId
    # Copied from the node so per-goal time queries don't need to look nodes up.
    goal_id: PyObjectId
    # minutes, logged_at and outcome stay empty while a timer is running.
    minutes: int | None = None
    logged_at: datetime | None = None
    outcome: WorkSessionOutcome | None = None
    note: str = ""
    # The energy level chosen on Today; empty for time logged by hand.
    focus_at_start: Focus | None = None
    # The picker call that led here, if the node was started from a Today card.
    suggestion_id: PyObjectId | None = None
    # Only set when the timer was used.
    timer: WorkSessionTimer | None = None
    # Local part of the day the timer started in, for best hours.
    hour_bucket: HourBucket | None = None

    # The running timer, if there is one; only one can run at a time.
    @classmethod
    async def get_active(cls) -> Self | None:
        return await cls.find_one({"logged_at": None})
