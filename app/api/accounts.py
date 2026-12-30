from typing import Annotated

from fastapi import APIRouter, Request, status
from pydantic import BaseModel, Field

from app.api.auth import LoggedInUser, LoginTokenHeader
from app.models.user import Email
from app.services import accounts
from app.services.accounts import (
    PASSWORD_MAX_LENGTH,
    PASSWORD_MIN_LENGTH,
    LoggedIn,
    UserView,
)

router = APIRouter(prefix="/auth", tags=["auth"])

NewPassword = Annotated[
    str, Field(min_length=PASSWORD_MIN_LENGTH, max_length=PASSWORD_MAX_LENGTH)
]
Password = Annotated[str, Field(max_length=PASSWORD_MAX_LENGTH)]


class SignUp(BaseModel):
    email: Email
    password: NewPassword


class LogIn(BaseModel):
    email: Email
    password: Password


class PasswordChange(BaseModel):
    current_password: Password
    new_password: NewPassword


def client_address(request: Request) -> str:
    return request.client.host if request.client else ""


@router.post("/sign-up", status_code=status.HTTP_201_CREATED)
async def sign_up(body: SignUp, request: Request) -> UserView:
    return await accounts.sign_up(body.email, body.password, client_address(request))


@router.post("/log-in")
async def log_in(body: LogIn, request: Request) -> LoggedIn:
    return await accounts.log_in(body.email, body.password, client_address(request))


@router.post("/log-out", status_code=status.HTTP_204_NO_CONTENT)
async def log_out(token: LoginTokenHeader) -> None:
    await accounts.log_out(token)


@router.get("/me")
async def get_me(user: LoggedInUser) -> UserView:
    return accounts.view_user(user)


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    body: PasswordChange, user: LoggedInUser, token: LoginTokenHeader, request: Request
) -> None:
    await accounts.change_password(
        user, body.current_password, body.new_password, token, client_address(request)
    )
