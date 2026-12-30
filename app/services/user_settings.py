from typing import Any

from pydantic import BaseModel

from app.encryption import encrypt
from app.llm.catalog import LLM_PROVIDERS, LlmProvider, LlmProviderInfo, default_model, find_model
from app.llm.client import check_api_key, spend_this_month_usd
from app.models.user_settings import UserSettings
from app.services.errors import InvalidError


# What the app sees: never the key itself, only whether one is saved and its last characters.
class UserSettingsView(BaseModel):
    llm_provider: LlmProvider
    llm_model: str
    # Every provider and model there is to choose from, with prices.
    llm_providers: list[LlmProviderInfo]
    # For the current provider.
    has_llm_api_key: bool
    llm_api_key_hint: str | None
    llm_monthly_cap_usd: float
    llm_spend_this_month_usd: float


async def get_user_settings() -> UserSettings:
    return await UserSettings.find_one({}) or UserSettings()


async def get_user_settings_view() -> UserSettingsView:
    user_settings = await get_user_settings()
    key = user_settings.llm_api_key
    return UserSettingsView(
        llm_provider=user_settings.llm_provider,
        llm_model=user_settings.current_llm_model.id,
        llm_providers=list(LLM_PROVIDERS.values()),
        has_llm_api_key=key is not None,
        llm_api_key_hint=f"…{key[-4:]}" if key else None,
        llm_monthly_cap_usd=user_settings.llm_monthly_cap_usd,
        llm_spend_this_month_usd=round(await spend_this_month_usd(), 4),
    )


# llm_api_key is for the provider in the same changes, or else the current one; None removes it.
async def update_user_settings(changes: dict[str, Any]) -> UserSettingsView:
    current = await get_user_settings()
    updated = current.model_copy(deep=True)
    if "llm_monthly_cap_usd" in changes:
        updated.llm_monthly_cap_usd = changes["llm_monthly_cap_usd"]
    if "llm_provider" in changes and changes["llm_provider"] != current.llm_provider:
        updated.llm_provider = changes["llm_provider"]
        updated.llm_model = default_model(updated.llm_provider).id
    if "llm_model" in changes:
        if find_model(updated.llm_provider, changes["llm_model"]) is None:
            raise InvalidError(f"{changes['llm_model']} isn't a model you can choose")
        updated.llm_model = changes["llm_model"]
    if "llm_api_key" in changes:
        if changes["llm_api_key"]:
            updated.encrypted_llm_api_keys[updated.llm_provider] = encrypt(changes["llm_api_key"])
        else:
            updated.encrypted_llm_api_keys.pop(updated.llm_provider, None)

    # A key may not have access to every model, so a new key or a new model is checked first.
    key = updated.llm_api_key
    if key is not None and (key, updated.llm_model) != (current.llm_api_key, current.llm_model):
        await check_api_key(updated.llm_provider, key, updated.current_llm_model)

    if await UserSettings.get(current.id) is None:
        await UserSettings.insert(updated)
    else:
        await UserSettings.replace(updated)
    return await get_user_settings_view()
