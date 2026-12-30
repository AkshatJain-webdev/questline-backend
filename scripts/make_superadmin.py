import argparse
import asyncio

from app.db import client
from app.models.user import User, UserStatus


async def main(email: str) -> None:
    try:
        user = await User.find_one({"email": email.lower()})
        if user is None:
            raise SystemExit(f"No account has the email {email}; sign up on the site first")
        await User.update(user.id, {"status": UserStatus.APPROVED, "is_superadmin": True})
        print(f"{user.email} is an approved superadmin")
    finally:
        await client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Make an account the approved superadmin.")
    parser.add_argument("email")
    asyncio.run(main(parser.parse_args().email))
