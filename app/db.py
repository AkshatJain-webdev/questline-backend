from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from typing import Any

from fastapi import FastAPI
from pymongo import ASCENDING, AsyncMongoClient
from pymongo.asynchronous.client_session import AsyncClientSession

from app.config import settings

# One client per process: it's a connection pool, and creating it doesn't connect yet.
# tz_aware so stored dates come back comparable with datetime.now(UTC).
client: AsyncMongoClient[dict[str, Any]] = AsyncMongoClient(settings.MONGO_DB_URI, tz_aware=True)
db = client[settings.MONGO_DB_NAME]

# Set inside transaction(); AppDBModel passes it to every call so they all join the transaction.
current_session: ContextVar[AsyncClientSession | None] = ContextVar("current_session", default=None)


# Commits if the block finishes, aborts if it raises.
@asynccontextmanager
async def transaction() -> AsyncGenerator[None]:
    async with client.start_session() as session, await session.start_transaction():
        token = current_session.set(session)
        try:
            yield
        finally:
            current_session.reset(token)


# Transactions only work on a replica set; a standalone server has no setName.
async def is_replica_set() -> bool:
    hello = await client.admin.command("hello")
    return "setName" in hello


async def create_indexes() -> None:
    await db["users"].create_index("email", unique=True)
    await db["login_tokens"].create_index("token_hash", unique=True)
    await db["login_tokens"].create_index("user_id")
    # MongoDB deletes expired logins itself.
    await db["login_tokens"].create_index("expires_at", expireAfterSeconds=0)
    await db["nodes"].create_index("slug", unique=True)
    await db["nodes"].create_index("goal_id")
    # Also serves lookups by node_id alone (index prefix), so node_id gets no index of its own.
    await db["prerequisites"].create_index(
        [("node_id", ASCENDING), ("prerequisite_node_id", ASCENDING)], unique=True
    )
    await db["prerequisites"].create_index("prerequisite_node_id")
    await db["work_sessions"].create_index("logged_at")
    await db["changesets"].create_index("created_at")
    await db["questions"].create_index("node_id")
    await db["attempts"].create_index("grade")
    await db["review_states"].create_index("node_id", unique=True)
    await db["review_states"].create_index("due_at")
    await db["evidence"].create_index("node_id")
    await db["bandit_arms"].create_index(
        [("goal_id", ASCENDING), ("focus", ASCENDING), ("hour_bucket", ASCENDING)], unique=True
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    try:
        await create_indexes()
        yield
    finally:
        await client.close()
