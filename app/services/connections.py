import secrets

from bson import ObjectId
from pydantic import BaseModel

from app.encryption import encrypt
from app.models.user import User, UserStatus
from app.services.accounts import hash_token


# The secrets themselves are only shown when created; the paths go after the backend's address.
class ConnectionsView(BaseModel):
    has_mcp_address: bool
    has_github_webhook: bool
    github_webhook_path: str


class NewMcpAddress(BaseModel):
    path: str


class NewGithubWebhook(BaseModel):
    path: str
    secret: str


def _github_webhook_path(user: User) -> str:
    return f"/api/webhooks/github/{user.id}"


def view_connections(user: User) -> ConnectionsView:
    return ConnectionsView(
        has_mcp_address=user.mcp_secret_hash is not None,
        has_github_webhook=user.github_webhook_secret is not None,
        github_webhook_path=_github_webhook_path(user),
    )


# Replaces the user's old address, which stops working at once.
async def create_mcp_address(user: User) -> NewMcpAddress:
    mcp_secret = secrets.token_urlsafe(32)
    await User.update(user.id, {"mcp_secret_hash": hash_token(mcp_secret)})
    return NewMcpAddress(path=f"/mcp/{mcp_secret}")


async def create_github_webhook(user: User) -> NewGithubWebhook:
    webhook_secret = secrets.token_urlsafe(32)
    await User.update(user.id, {"encrypted_github_webhook_secret": encrypt(webhook_secret)})
    return NewGithubWebhook(path=_github_webhook_path(user), secret=webhook_secret)


async def get_user_by_mcp_secret(mcp_secret: str) -> User | None:
    return await User.find_one(
        {"mcp_secret_hash": hash_token(mcp_secret), "status": UserStatus.APPROVED}
    )


async def get_github_webhook_secret(user_id: ObjectId) -> str | None:
    user = await User.find_one({"_id": user_id, "status": UserStatus.APPROVED})
    return user.github_webhook_secret if user else None
