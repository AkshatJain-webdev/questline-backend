from fastapi import APIRouter

from app.api.local_time import UtcOffsetMinutes
from app.services import daily_brief
from app.services.daily_brief import DailyBrief

router = APIRouter(prefix="/brief", tags=["daily brief"])


@router.get("/daily")
async def get_daily_brief(utc_offset_minutes: UtcOffsetMinutes = 0) -> DailyBrief:
    return await daily_brief.get_daily_brief(utc_offset_minutes)
