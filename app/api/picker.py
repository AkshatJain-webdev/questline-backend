from fastapi import APIRouter
from pydantic import BaseModel, Field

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


@router.post("")
async def pick(body: PickerRequest) -> PickerResult:
    return await picker.pick(body.focus, body.minutes_available, body.avoid_goal_ids)
