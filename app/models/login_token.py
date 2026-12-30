from datetime import datetime
from typing import ClassVar

from app.models.base import AppDBModel
from app.models.common import PyObjectId


# One logged-in device. Only the token's hash is kept, so a leaked database can't log anyone in.
class LoginToken(AppDBModel):
    COLLECTION: ClassVar[str] = "login_tokens"
    HAS_OWNER: ClassVar[bool] = False

    user_id: PyObjectId
    token_hash: str
    created_at: datetime
    expires_at: datetime
