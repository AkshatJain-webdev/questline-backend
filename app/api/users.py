from fastapi import APIRouter, Depends

from app.api.auth import Superadmin, require_superadmin
from app.models.common import PyObjectId
from app.models.user import UserStatus
from app.services import accounts
from app.services.accounts import UserView

router = APIRouter(prefix="/users", tags=["users"], dependencies=[Depends(require_superadmin)])


@router.get("")
async def list_users() -> list[UserView]:
    return await accounts.list_users()


@router.post("/{user_id}/approve")
async def approve_user(user_id: PyObjectId, superadmin: Superadmin) -> UserView:
    return await accounts.review_user(user_id, UserStatus.APPROVED, superadmin)


@router.post("/{user_id}/reject")
async def reject_user(user_id: PyObjectId, superadmin: Superadmin) -> UserView:
    return await accounts.review_user(user_id, UserStatus.REJECTED, superadmin)
