from typing import Any, ClassVar, Self

from bson import ObjectId
from pydantic import BaseModel, ConfigDict, Field

from app.db import current_session, current_user_id, db
from app.models.common import PyObjectId

# A Mongo filter, e.g. {"status": "open"} or {"_id": {"$in": ids}}.
Query = dict[str, Any]
# Field name and direction pairs, e.g. [("created_at", -1)].
Sort = list[tuple[str, int]]


class AppDBModel(BaseModel):
    COLLECTION: ClassVar[str]
    # False only for accounts and logins, which are read before anyone is logged in.
    HAS_OWNER: ClassVar[bool] = True
    model_config = ConfigDict(populate_by_name=True)

    # Generated here, as pymongo would anyway, so a model always has an id; stored as _id.
    id: PyObjectId = Field(default_factory=ObjectId, validation_alias="_id")

    # Added to every query and stored document, so no service can reach another user's data.
    @classmethod
    def _owner_fields(cls) -> dict[str, Any]:
        if not cls.HAS_OWNER:
            return {}
        user_id = current_user_id.get()
        if user_id is None:
            raise RuntimeError(f"{cls.__name__} data was used without a current user")
        return {"user_id": user_id}

    @classmethod
    async def insert(cls, model: Self) -> Self:
        document = {
            "_id": model.id,
            **model.model_dump(exclude={"id"}),
            **cls._owner_fields(),
        }
        await db[cls.COLLECTION].insert_one(document, session=current_session.get())
        return model

    @classmethod
    async def replace(cls, model: Self) -> None:
        await db[cls.COLLECTION].replace_one(
            {"_id": model.id, **cls._owner_fields()},
            {**model.model_dump(exclude={"id"}), **cls._owner_fields()},
            session=current_session.get(),
        )

    # Sets only these fields, for when the caller doesn't hold the whole document.
    @classmethod
    async def update(cls, model_id: ObjectId, changes: dict[str, Any]) -> bool:
        result = await db[cls.COLLECTION].update_one(
            {"_id": model_id, **cls._owner_fields()},
            {"$set": changes},
            session=current_session.get(),
        )
        return result.matched_count == 1

    @classmethod
    async def get(cls, model_id: ObjectId) -> Self | None:
        return await cls.find_one({"_id": model_id})

    @classmethod
    async def find_one(cls, query: Query) -> Self | None:
        document = await db[cls.COLLECTION].find_one(
            {**query, **cls._owner_fields()}, session=current_session.get()
        )
        return cls.model_validate(document) if document else None

    @classmethod
    async def find(cls, query: Query | None = None, sort: Sort | None = None) -> list[Self]:
        cursor = db[cls.COLLECTION].find(
            {**(query or {}), **cls._owner_fields()}, sort=sort, session=current_session.get()
        )
        return [cls.model_validate(document) async for document in cursor]

    # Unique values of one field, e.g. the goal ids of some nodes.
    @classmethod
    async def distinct(cls, field: str, query: Query | None = None) -> list[Any]:
        return await db[cls.COLLECTION].distinct(
            field, {**(query or {}), **cls._owner_fields()}, session=current_session.get()
        )

    @classmethod
    async def delete(cls, model_id: ObjectId) -> bool:
        return await cls.delete_many({"_id": model_id}) == 1

    # Returns how many were deleted.
    @classmethod
    async def delete_many(cls, query: Query) -> int:
        result = await db[cls.COLLECTION].delete_many(
            {**query, **cls._owner_fields()}, session=current_session.get()
        )
        return result.deleted_count
