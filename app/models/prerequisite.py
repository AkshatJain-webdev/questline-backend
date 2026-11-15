from typing import ClassVar, Self

from bson import ObjectId

from app.models.base import AppDBModel, Query
from app.models.common import PyObjectId


def _involving_nodes_query(node_ids: list[ObjectId]) -> Query:
    return {"$or": [{"node_id": {"$in": node_ids}}, {"prerequisite_node_id": {"$in": node_ids}}]}


class Prerequisite(AppDBModel):
    COLLECTION: ClassVar[str] = "prerequisites"

    # prerequisite_node_id must be done before node_id can open.
    node_id: PyObjectId
    prerequisite_node_id: PyObjectId

    # Nodes that list any of these as a prerequisite.
    @classmethod
    async def list_dependent_ids(cls, prerequisite_node_ids: list[ObjectId]) -> list[ObjectId]:
        return await cls.distinct(
            "node_id", {"prerequisite_node_id": {"$in": prerequisite_node_ids}}
        )

    # Every prerequisite with any of these nodes on either side.
    @classmethod
    async def list_involving_nodes(cls, node_ids: list[ObjectId]) -> list[Self]:
        return await cls.find(_involving_nodes_query(node_ids))

    @classmethod
    async def delete_involving_nodes(cls, node_ids: list[ObjectId]) -> None:
        await cls.delete_many(_involving_nodes_query(node_ids))
