from typing import Any

from pydantic import BaseModel

from app.config import settings
from app.encryption import encrypt
from app.llm.client import check_api_key, spend_this_month_usd
from app.models.user_settings import UserSettings


# What the app sees: never the key itself, only whether one is saved and its last characters.
class UserSettingsView(BaseModel):
    has_anthropic_api_key: bool
    anthropic_api_key_hint: str | None
    llm_model: str
    llm_monthly_cap_usd: float
    llm_spend_this_month_usd: float


async def get_user_settings() -> UserSettings:
    return await UserSettings.find_one({}) or UserSettings()


async def get_user_settings_view() -> UserSettingsView:
    user_settings = await get_user_settings()
    key = user_settings.anthropic_api_key
    return UserSettingsView(
        has_anthropic_api_key=key is not None,
        anthropic_api_key_hint=f"…{key[-4:]}" if key else None,
        llm_model=settings.LLM_MODEL,
        llm_monthly_cap_usd=user_settings.llm_monthly_cap_usd,
        llm_spend_this_month_usd=round(await spend_this_month_usd(), 4),
    )


async def update_user_settings(changes: dict[str, Any]) -> UserSettingsView:
    if "anthropic_api_key" in changes:
        key = changes.pop("anthropic_api_key")
        if key:
            await check_api_key(key)
        changes["encrypted_anthropic_api_key"] = encrypt(key) if key else None
    current = await get_user_settings()
    updated = current.model_copy(update=changes)
    if await UserSettings.get(current.id) is None:
        await UserSettings.insert(updated)
    else:
        await UserSettings.replace(updated)
    return await get_user_settings_view()
