from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.llm.catalog import LlmProvider
from app.services import user_settings
from app.services.user_settings import UserSettingsView

router = APIRouter(prefix="/settings", tags=["settings"])


# Only the fields sent change; llm_api_key null removes the saved key.
class UserSettingsUpdate(BaseModel):
    llm_provider: LlmProvider | None = None
    llm_model: str | None = None
    llm_api_key: str | None = None
    llm_monthly_cap_usd: float | None = Field(default=None, ge=0)


@router.get("")
async def get_user_settings() -> UserSettingsView:
    return await user_settings.get_user_settings_view()


@router.patch("")
async def update_user_settings(body: UserSettingsUpdate) -> UserSettingsView:
    changes = body.model_dump(exclude_unset=True)
    for field in ("llm_provider", "llm_model", "llm_monthly_cap_usd"):
        if field in changes and changes[field] is None:
            del changes[field]
    if changes.get("llm_api_key") is not None:
        changes["llm_api_key"] = changes["llm_api_key"].strip()
    return await user_settings.update_user_settings(changes)
