from datetime import datetime
from typing import ClassVar

from pydantic import Field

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
