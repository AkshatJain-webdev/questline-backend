from fastapi import APIRouter

from app.api.local_time import UtcOffsetMinutes
from app.services import stats
from app.services.stats import Consistency

router = APIRouter(prefix="/stats", tags=["stats"])


@router.get("/consistency")
async def get_consistency(utc_offset_minutes: UtcOffsetMinutes = 0) -> Consistency:
    return await stats.get_consistency(utc_offset_minutes)
