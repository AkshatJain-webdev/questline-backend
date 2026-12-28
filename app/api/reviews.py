from fastapi import APIRouter

from app.services import reviews
from app.services.reviews import DueReview

router = APIRouter(prefix="/reviews", tags=["reviews"])


@router.get("/due")
async def list_due_reviews() -> list[DueReview]:
    return await reviews.list_due_reviews()
