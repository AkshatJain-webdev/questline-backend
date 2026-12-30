import hashlib
import hmac
import secrets
from typing import Annotated

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import settings
from app.models.user import User
from app.services import accounts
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


async def require_login(token: LoginTokenHeader) -> User:
    user = await accounts.get_user_by_login_token(token)
    if user is None:
        raise UnauthorizedError("Your login has ended; log in again")
    return user


LoggedInUser = Annotated[User, Depends(require_login)]


async def require_superadmin(user: LoggedInUser) -> User:
    if not user.is_superadmin:
        raise ForbiddenError("Only a superadmin can do this")
    return user


Superadmin = Annotated[User, Depends(require_superadmin)]


async def require_api_token(authorization: Annotated[str | None, Header()] = None) -> None:
    if settings.API_TOKEN is None:
        return
    expected = f"Bearer {settings.API_TOKEN}".encode()
    if authorization is None or not secrets.compare_digest(authorization.encode(), expected):
        raise UnauthorizedError("Log in with the API token")


# GitHub signs the raw body with the secret entered on the webhook's page.
async def require_github_signature(
    request: Request, x_hub_signature_256: Annotated[str | None, Header()] = None
) -> None:
    if settings.GITHUB_WEBHOOK_SECRET is None:
        raise UnauthorizedError("GITHUB_WEBHOOK_SECRET isn't set")
    digest = hmac.new(
        settings.GITHUB_WEBHOOK_SECRET.encode(), await request.body(), hashlib.sha256
    ).hexdigest()
    expected = f"sha256={digest}".encode()
    if x_hub_signature_256 is None or not secrets.compare_digest(
        x_hub_signature_256.encode(), expected
    ):
        raise UnauthorizedError("The signature doesn't match GITHUB_WEBHOOK_SECRET")
