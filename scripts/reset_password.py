import argparse
import asyncio
from getpass import getpass

from app.db import client
from app.models.user import User
from app.services.accounts import PASSWORD_MAX_LENGTH, PASSWORD_MIN_LENGTH, reset_password


async def main(email: str) -> None:
    try:
        user = await User.find_one({"email": email.lower()})
        if user is None:
            raise SystemExit(f"No account has the email {email}")
        password = getpass("New password: ")
        if not PASSWORD_MIN_LENGTH <= len(password) <= PASSWORD_MAX_LENGTH:
            raise SystemExit(
                f"The password must be {PASSWORD_MIN_LENGTH} to {PASSWORD_MAX_LENGTH} characters"
            )
        await reset_password(user, password)
        print(f"Changed the password of {user.email} and logged out all its devices")
    finally:
        await client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Set a new password for an account.")
    parser.add_argument("email")
    asyncio.run(main(parser.parse_args().email))
