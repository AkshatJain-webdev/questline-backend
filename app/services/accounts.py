import asyncio
import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from bson import ObjectId
from limits import parse
from limits.aio.storage import MemoryStorage
from limits.aio.strategies import MovingWindowRateLimiter
from pydantic import BaseModel
from pymongo.errors import DuplicateKeyError

from app.models.common import PyObjectId
from app.models.login_token import LoginToken
from app.models.user import User, UserStatus
from app.services.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    TooManyRequestsError,
    UnauthorizedError,
)

LOGIN_DURATION = timedelta(days=30)
PASSWORD_MIN_LENGTH = 8
# Keeps anyone from tying up the server with hashing huge passwords.
PASSWORD_MAX_LENGTH = 128

# OWASP's low-memory settings; the library's default of 64 MB per login is a lot for a small server.
password_hasher = PasswordHasher(time_cost=2, memory_cost=19 * 1024, parallelism=1)
# Checked when the email is unknown, so the response takes as long as for a wrong password.
UNKNOWN_EMAIL_HASH = password_hasher.hash(secrets.token_urlsafe())

# Counted in memory, since the app runs as one process.
rate_limiter = MovingWindowRateLimiter(MemoryStorage())
PASSWORD_ATTEMPTS_PER_ADDRESS = parse("5 per 15 minutes")
# Higher, so a stranger's wrong guesses don't quickly lock the owner out.
PASSWORD_ATTEMPTS_PER_EMAIL = parse("30 per 15 minutes")
SIGN_UPS_PER_ADDRESS = parse("5 per hour")
SIGN_UPS_IN_TOTAL = parse("50 per hour")


# An account as its owner and superadmins see it, without the password hash.
class UserView(BaseModel):
    id: PyObjectId
    email: str
    status: UserStatus
    is_superadmin: bool
    created_at: datetime


class LoggedIn(BaseModel):
    token: str
    user: UserView


def view_user(user: User) -> UserView:
    return UserView.model_validate(user.model_dump())


# A fast hash is enough for tokens: unlike passwords, they are long and random.
def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# In a thread, since hashing is slow on purpose and would hold up every other request.
async def _hash_password(password: str) -> str:
    return await asyncio.to_thread(password_hasher.hash, password)


async def _is_right_password(password_hash: str, password: str) -> bool:
    try:
        return await asyncio.to_thread(password_hasher.verify, password_hash, password)
    except VerifyMismatchError:
        return False


# Every attempt counts before it's checked, so guesses sent at the same time can't slip past.
async def _check_password(user: User | None, email: str, password: str, address: str) -> bool:
    within_limits = await rate_limiter.hit(
        PASSWORD_ATTEMPTS_PER_ADDRESS, "password", email, address
    ) and await rate_limiter.hit(PASSWORD_ATTEMPTS_PER_EMAIL, "password", email)
    if not within_limits:
        raise TooManyRequestsError("Too many attempts; try again in 15 minutes")
    is_right = await _is_right_password(
        user.password_hash if user else UNKNOWN_EMAIL_HASH, password
    )
    if user is None or not is_right:
        return False
    await rate_limiter.clear(PASSWORD_ATTEMPTS_PER_ADDRESS, "password", email, address)
    return True


async def sign_up(email: str, password: str, address: str) -> UserView:
    within_limits = await rate_limiter.hit(
        SIGN_UPS_PER_ADDRESS, "sign-up", address
    ) and await rate_limiter.hit(SIGN_UPS_IN_TOTAL, "sign-up")
    if not within_limits:
        raise TooManyRequestsError("Too many sign-ups; try again in an hour")
    user = User(
        email=email, password_hash=await _hash_password(password), created_at=datetime.now(UTC)
    )
    try:
        return view_user(await User.insert(user))
    except DuplicateKeyError:
        raise ConflictError("There is already an account with this email") from None


async def log_in(email: str, password: str, address: str) -> LoggedIn:
    user = await User.find_one({"email": email})
    is_right = await _check_password(user, email, password, address)
    if user is None or not is_right:
        raise UnauthorizedError("Wrong email or password")
    if user.status == UserStatus.PENDING:
        raise ForbiddenError("This account is waiting for approval")
    if user.status == UserStatus.REJECTED:
        raise ForbiddenError("This account was not approved")

    token = secrets.token_urlsafe(32)
    now = datetime.now(UTC)
    await LoginToken.insert(
        LoginToken(
            user_id=user.id,
            token_hash=hash_token(token),
            created_at=now,
            expires_at=now + LOGIN_DURATION,
        )
    )
    return LoggedIn(token=token, user=view_user(user))


# The status is checked on every request, so a rejected user is out at once.
async def get_user_by_login_token(token: str) -> User | None:
    login_token = await LoginToken.find_one(
        {"token_hash": hash_token(token), "expires_at": {"$gt": datetime.now(UTC)}}
    )
    if login_token is None:
        return None
    return await User.find_one({"_id": login_token.user_id, "status": UserStatus.APPROVED})


async def log_out(token: str) -> None:
    await LoginToken.delete_many({"token_hash": hash_token(token)})


# Logs out every other device, in case the old password was known to someone else.
async def change_password(
    user: User, current_password: str, new_password: str, token: str, address: str
) -> None:
    if not await _check_password(user, user.email, current_password, address):
        raise ConflictError("The current password is wrong")
    await User.update(user.id, {"password_hash": await _hash_password(new_password)})
    await LoginToken.delete_many({"user_id": user.id, "token_hash": {"$ne": hash_token(token)}})


# For scripts/reset_password.py; the site has no way to reset a forgotten password yet.
async def reset_password(user: User, new_password: str) -> None:
    await User.update(user.id, {"password_hash": await _hash_password(new_password)})
    await LoginToken.delete_many({"user_id": user.id})


# Waiting accounts first, then the rest; newest first within each.
async def list_users() -> list[UserView]:
    users = await User.find(sort=[("created_at", -1)])
    users.sort(key=lambda user: user.status != UserStatus.PENDING)
    return [view_user(user) for user in users]


# Keeps the user's data either way, so approving a rejected user restores everything.
async def review_user(user_id: ObjectId, status: UserStatus, superadmin: User) -> UserView:
    if user_id == superadmin.id and status == UserStatus.REJECTED:
        raise ConflictError("You can't reject your own account")
    if not await User.update(user_id, {"status": status}):
        raise NotFoundError(f"User {user_id} not found")
    if status == UserStatus.REJECTED:
        await LoginToken.delete_many({"user_id": user_id})
    user = await User.get(user_id)
    assert user is not None
    return view_user(user)
