import random

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.api.local_time import UtcOffsetMinutes
from app.models.common import PyObjectId
from app.models.node import Focus
from app.services import picker
from app.services.picker import PickerResult

router = APIRouter(prefix="/picker", tags=["picker"])


class PickerRequest(BaseModel):
    focus: Focus
    minutes_available: int = Field(gt=0)
    # Each "I'm bored of this" adds the top card's goal, so these goals are left out.
    avoid_goal_ids: list[PyObjectId] = Field(default_factory=list)
    # Set when Skip goal was pressed on this earlier suggestion's best pick.
    skipped_suggestion_id: PyObjectId | None = None


@router.post("")
async def pick(body: PickerRequest, utc_offset_minutes: UtcOffsetMinutes = 0) -> PickerResult:
    return await picker.pick(
        body.focus,
        body.minutes_available,
        body.avoid_goal_ids,
        utc_offset_minutes,
        random.Random(),
        body.skipped_suggestion_id,
    )
