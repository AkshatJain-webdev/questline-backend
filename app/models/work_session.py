from datetime import datetime
from enum import StrEnum
from typing import ClassVar, Self

from bson import ObjectId

from app.db import db
from app.models.base import AppDBModel
from app.models.common import PyObjectId
from app.models.node import Focus


class WorkSessionOutcome(StrEnum):
    DONE = "done"
    PARTIAL = "partial"
    ABANDONED = "abandoned"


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
    timer_started_at: datetime | None = None
    timer_ended_at: datetime | None = None

    # The running timer, if there is one; only one can run at a time.
    @classmethod
    async def get_active(cls) -> Self | None:
        document = await db[cls.COLLECTION].find_one({"logged_at": None})
        return cls.model_validate(document) if document else None

    @classmethod
    async def list_logged_since(cls, since: datetime) -> list[Self]:
        cursor = db[cls.COLLECTION].find({"logged_at": {"$gte": since}})
        return [cls.model_validate(document) async for document in cursor]

    # Goals that have ever had a work session, running or finished.
    @classmethod
    async def list_worked_goal_ids(cls) -> list[ObjectId]:
        return await db[cls.COLLECTION].distinct("goal_id")

    @classmethod
    async def delete_for_nodes(cls, node_ids: list[ObjectId]) -> None:
        await db[cls.COLLECTION].delete_many({"node_id": {"$in": node_ids}})
