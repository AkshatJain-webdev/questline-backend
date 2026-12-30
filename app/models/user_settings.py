from typing import ClassVar

from pydantic import Field

from app.encryption import decrypt
from app.llm.catalog import LlmModel, LlmProvider, default_model, find_model
from app.models.base import AppDBModel


# Settings the user changes in the app; each user has one document. Deploy settings live in config.py.
class UserSettings(AppDBModel):
    COLLECTION: ClassVar[str] = "user_settings"

    llm_provider: LlmProvider = LlmProvider.ANTHROPIC
    # A model id from llm/catalog.py, always one of llm_provider's.
    llm_model: str = default_model(LlmProvider.ANTHROPIC).id
    # The user's own keys, one per provider, used only for question generation, grading and splits.
    encrypted_llm_api_keys: dict[LlmProvider, str] = Field(default_factory=dict)
    # Across all providers.
    llm_monthly_cap_usd: float = 5.0

    # The current provider's key.
    @property
    def llm_api_key(self) -> str | None:
        encrypted_key = self.encrypted_llm_api_keys.get(self.llm_provider)
        return decrypt(encrypted_key) if encrypted_key else None

    # The default when the chosen model has since been taken out of the catalog.
    @property
    def current_llm_model(self) -> LlmModel:
        return find_model(self.llm_provider, self.llm_model) or default_model(self.llm_provider)
