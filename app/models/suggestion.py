from datetime import datetime
from typing import ClassVar

from bson import ObjectId
from pydantic import Field

from app.db import db
from app.models.base import AppDBModel
from app.models.common import PyObjectId
from app.models.node import Focus


# One picker call: what was asked for, what was shown, and what got started from it.
class Suggestion(AppDBModel):
    COLLECTION: ClassVar[str] = "suggestions"

    created_at: datetime
    focus: Focus
    minutes_available: int
    avoid_goal_ids: list[PyObjectId] = Field(default_factory=list)
    # The cards shown, best first.
    candidate_node_ids: list[PyObjectId]
    chosen_node_id: PyObjectId | None = None

    @classmethod
    async def set_chosen_node(cls, suggestion_id: ObjectId, node_id: ObjectId) -> bool:
        result = await db[cls.COLLECTION].update_one(
            {"_id": suggestion_id}, {"$set": {"chosen_node_id": node_id}}
        )
        return result.matched_count == 1
