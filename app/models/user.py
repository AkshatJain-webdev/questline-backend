from datetime import datetime
from enum import StrEnum
from typing import Annotated, ClassVar

from pydantic import AfterValidator, EmailStr

from app.encryption import decrypt
from app.models.base import AppDBModel

# Lowercase, so the same address typed in another case is the same account.
Email = Annotated[EmailStr, AfterValidator(str.lower)]


class UserStatus(StrEnum):
    # Signed up and waiting for a superadmin's review.
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class User(AppDBModel):
    COLLECTION: ClassVar[str] = "users"
    HAS_OWNER: ClassVar[bool] = False

    email: Email
    password_hash: str
    # Only an approved user can log in.
    status: UserStatus = UserStatus.PENDING
    is_superadmin: bool = False
    created_at: datetime
    # Identifies the user's personal MCP address, /mcp/<secret>.
    mcp_secret_hash: str | None = None
    encrypted_github_webhook_secret: str | None = None

    # GitHub signs pushes with it, so it has to be readable, not just hashed.
    @property
    def github_webhook_secret(self) -> str | None:
        if self.encrypted_github_webhook_secret is None:
            return None
        return decrypt(self.encrypted_github_webhook_secret)
