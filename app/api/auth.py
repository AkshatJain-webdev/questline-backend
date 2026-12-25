import secrets
from typing import Annotated

from fastapi import Header

from app.config import settings
from app.services.errors import UnauthorizedError


async def require_api_token(authorization: Annotated[str | None, Header()] = None) -> None:
    if settings.api_token is None:
        return
    expected = f"Bearer {settings.api_token}".encode()
    if authorization is None or not secrets.compare_digest(authorization.encode(), expected):
        raise UnauthorizedError("Log in with the API token")
