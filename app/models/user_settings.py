from typing import ClassVar

from app.encryption import decrypt
from app.models.base import AppDBModel


# Settings the user changes in the app; each user has one document. Deploy settings live in config.py.
class UserSettings(AppDBModel):
    COLLECTION: ClassVar[str] = "user_settings"

    # The user's own key, used only for their question generation and grading.
    encrypted_anthropic_api_key: str | None = None
    llm_monthly_cap_usd: float = 5.0

    @property
    def anthropic_api_key(self) -> str | None:
        if self.encrypted_anthropic_api_key is None:
            return None
        return decrypt(self.encrypted_anthropic_api_key)
