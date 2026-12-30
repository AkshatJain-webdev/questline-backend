import hashlib
import hmac
import secrets
from typing import Annotated

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.db import current_user_id
from app.models.common import PyObjectId
from app.models.user import User
from app.services import accounts, connections
from app.services.errors import ForbiddenError, UnauthorizedError


async def get_login_token(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ],
) -> str:
    if credentials is None:
        raise UnauthorizedError("Log in first")
    return credentials.credentials


LoginTokenHeader = Annotated[str, Depends(get_login_token)]


# Everything the request does afterwards reads and writes this user's data.
async def require_login(token: LoginTokenHeader) -> User:
    user = await accounts.get_user_by_login_token(token)
    if user is None:
        raise UnauthorizedError("Your login has ended; log in again")
    current_user_id.set(user.id)
    return user


LoggedInUser = Annotated[User, Depends(require_login)]


async def require_superadmin(user: LoggedInUser) -> User:
    if not user.is_superadmin:
        raise ForbiddenError("Only a superadmin can do this")
    return user


Superadmin = Annotated[User, Depends(require_superadmin)]


# GitHub signs the raw body with the secret from the user's Settings page.
async def require_github_signature(
    user_id: PyObjectId,
    request: Request,
    x_hub_signature_256: Annotated[str | None, Header()] = None,
) -> None:
    webhook_secret = await connections.get_github_webhook_secret(user_id)
    if webhook_secret is None:
        raise UnauthorizedError("This webhook address isn't in use")
    digest = hmac.new(webhook_secret.encode(), await request.body(), hashlib.sha256).hexdigest()
    expected = f"sha256={digest}".encode()
    if x_hub_signature_256 is None or not secrets.compare_digest(
        x_hub_signature_256.encode(), expected
    ):
        raise UnauthorizedError("The signature doesn't match the secret from Settings")
    current_user_id.set(user_id)
