import hashlib
import hmac
import secrets
from typing import Annotated

from fastapi import Header, Request

from app.config import settings
from app.services.errors import UnauthorizedError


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
