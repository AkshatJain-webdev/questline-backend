from fastapi import APIRouter

from app.api.local_time import UtcOffsetMinutes
from app.services import stats
from app.services.stats import Consistency, StatsOverview

router = APIRouter(prefix="/stats", tags=["stats"])


@router.get("/consistency")
async def get_consistency(utc_offset_minutes: UtcOffsetMinutes = 0) -> Consistency:
    return await stats.get_consistency(utc_offset_minutes)


@router.get("/overview")
async def get_stats_overview(utc_offset_minutes: UtcOffsetMinutes = 0) -> StatsOverview:
    return await stats.get_stats_overview(utc_offset_minutes)
