from typing import ClassVar

from app.models.base import AppDBModel


# Settings the user changes in the app; each user has one document. Deploy settings live in config.py.
class UserSettings(AppDBModel):
    COLLECTION: ClassVar[str] = "user_settings"

    # The user's own key, used only for their question generation and grading.
    anthropic_api_key: str | None = None
    llm_monthly_cap_usd: float = 5.0
