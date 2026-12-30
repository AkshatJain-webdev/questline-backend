import argparse
import asyncio

from app.db import client, create_indexes, db
from app.encryption import encrypt
from app.models.user import User, UserStatus

OWNED_COLLECTIONS = [
    "attempts",
    "bandit_arms",
    "changesets",
    "evidence",
    "goals",
    "interviews",
    "knowledge_tests",
    "llm_calls",
    "nodes",
    "prerequisites",
    "questions",
    "review_states",
    "suggestions",
    "user_settings",
    "work_sessions",
]

# From before accounts; the unique ones would stop two users having the same slug.
OLD_INDEXES = [
    ("nodes", "slug_1"),
    ("nodes", "goal_id_1"),
    ("prerequisites", "node_id_1_prerequisite_node_id_1"),
    ("prerequisites", "prerequisite_node_id_1"),
    ("work_sessions", "logged_at_1"),
    ("changesets", "created_at_1"),
    ("questions", "node_id_1"),
    ("attempts", "grade_1"),
    ("review_states", "node_id_1"),
    ("review_states", "due_at_1"),
    ("evidence", "node_id_1"),
    ("bandit_arms", "goal_id_1_focus_1_hour_bucket_1"),
]


async def drop_old_indexes() -> None:
    for collection, index in OLD_INDEXES:
        if index in await db[collection].index_information():
            await db[collection].drop_index(index)


# Keys saved before they were encrypted.
async def encrypt_claude_keys() -> None:
    async for user_settings in db["user_settings"].find({"anthropic_api_key": {"$exists": True}}):
        key = user_settings["anthropic_api_key"]
        await db["user_settings"].update_one(
            {"_id": user_settings["_id"]},
            {
                "$set": {"encrypted_anthropic_api_key": encrypt(key) if key else None},
                "$unset": {"anthropic_api_key": ""},
            },
        )


async def main(email: str) -> None:
    try:
        user = await User.find_one({"email": email.lower()})
        if user is None:
            raise SystemExit(f"No account has the email {email}; sign up on the site first")

        # Only data without an owner, from before accounts, so rerunning changes nothing.
        for collection in OWNED_COLLECTIONS:
            assigned = await db[collection].update_many(
                {"user_id": {"$exists": False}}, {"$set": {"user_id": user.id}}
            )
            if assigned.modified_count > 0:
                print(f"Assigned {assigned.modified_count} {collection}")
        await encrypt_claude_keys()
        await drop_old_indexes()
        await create_indexes()

        await User.update(user.id, {"status": UserStatus.APPROVED, "is_superadmin": True})
        print(f"{user.email} is an approved superadmin")
    finally:
        await client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Make an account the approved superadmin and give it all data without an owner."
    )
    parser.add_argument("email")
    asyncio.run(main(parser.parse_args().email))
