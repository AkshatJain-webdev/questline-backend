from typing import Any

from bson import ObjectId
from pydantic import ValidationError
from pymongo.errors import DuplicateKeyError

from app.algorithms.picker import FOCUS_LEVELS
from app.models.attempt import Attempt
from app.models.evidence import Evidence
from app.models.goal import Goal
from app.models.knowledge_test import KnowledgeTest
from app.models.node import Focus, Node, NodeStatus
from app.models.prerequisite import Prerequisite
from app.models.question import Question
from app.models.review_state import ReviewState
from app.models.work_session import WorkSession
from app.services.errors import ConflictError, InvalidError, NotFoundError
from app.services.lifecycle import recompute_statuses
from app.services.prerequisites import add_prerequisite

# Abandoned this often, a node is probably too big to finish in one sitting.
SPLIT_ABANDON_COUNT = 2


def _auto_prerequisite_parent_id(node: Node) -> ObjectId | None:
    # A non-optional child must be done before its parent can open.
    return None if node.optional else node.parent_id


async def _check_parent(node: Node) -> None:
    if node.parent_id is None:
        return
    parent = await Node.get(node.parent_id)
    if parent is None:
        raise NotFoundError(f"Parent node {node.parent_id} not found")
    if parent.goal_id != node.goal_id:
        raise ConflictError("A node's parent must belong to the same goal")

    # Reaching this node while walking up from the new parent would loop the display tree.
    ancestor: Node | None = parent
    while ancestor is not None:
        if ancestor.id == node.id:
            raise ConflictError("A node can't be moved under itself or one of its descendants")
        ancestor = await Node.get(ancestor.parent_id) if ancestor.parent_id is not None else None


async def create_node(node: Node) -> Node:
    if await Goal.get(node.goal_id) is None:
        raise NotFoundError(f"Goal {node.goal_id} not found")
    await _check_parent(node)

    try:
        created = await Node.insert(node)
    except DuplicateKeyError:
        raise ConflictError(f"Slug {node.slug!r} is already taken") from None

    parent_id = _auto_prerequisite_parent_id(created)
    if parent_id is not None:
        await add_prerequisite(parent_id, created.id)
    await recompute_statuses([created.id])
    return await get_node(created.id)


async def list_nodes() -> list[Node]:
    return await Node.find()


async def get_node(node_id: ObjectId) -> Node:
    node = await Node.get(node_id)
    if node is None:
        raise NotFoundError(f"Node {node_id} not found")
    return node


async def list_nodes_to_split() -> list[Node]:
    return await Node.find(
        {
            "abandon_count": {"$gte": SPLIT_ABANDON_COUNT},
            "status": {"$nin": [NodeStatus.DONE, NodeStatus.ARCHIVED]},
        },
        sort=[("abandon_count", -1)],
    )


async def get_node_by_slug(slug: str) -> Node:
    node = await Node.find_one({"slug": slug})
    if node is None:
        raise NotFoundError(f"Node {slug} not found")
    return node


# Focus works as in the picker: a node needing this much focus or less.
async def list_open_nodes(
    goal_id: ObjectId | None, focus: Focus | None, max_minutes: int | None
) -> list[Node]:
    query: dict[str, Any] = {"status": NodeStatus.OPEN}
    if goal_id is not None:
        query["goal_id"] = goal_id
    if focus is not None:
        query["focus"] = {"$in": FOCUS_LEVELS[: FOCUS_LEVELS.index(focus) + 1]}
    if max_minutes is not None:
        query["est_minutes"] = {"$lte": max_minutes}
    return await Node.find(query, sort=[("slug", 1)])


async def update_node(node_id: ObjectId, changes: dict[str, Any]) -> Node:
    current = await get_node(node_id)
    try:
        updated = Node.model_validate(current.model_dump() | changes)
    except ValidationError as error:
        raise InvalidError.from_validation_error(error) from None
    if updated.goal_id != current.goal_id:
        raise ConflictError("A node can't be moved to another goal")
    if updated.slug != current.slug:
        raise ConflictError("A node's slug is permanent; it's referenced from commit messages")
    work_has_begun = (
        current.status in (NodeStatus.IN_PROGRESS, NodeStatus.DONE) or current.consumed_minutes > 0
    )
    if updated.est_minutes != current.est_minutes and work_has_begun:
        raise ConflictError("The estimate can't be changed once work on the node has begun")
    await _check_parent(updated)

    old_parent_id = _auto_prerequisite_parent_id(current)
    new_parent_id = _auto_prerequisite_parent_id(updated)
    # Added first: it's the only step that can fail (a cycle), so nothing is half-changed.
    if new_parent_id is not None and new_parent_id != old_parent_id:
        await add_prerequisite(new_parent_id, node_id)
    await Node.replace(updated)
    if old_parent_id is not None and old_parent_id != new_parent_id:
        await Prerequisite.delete_many({"node_id": old_parent_id, "prerequisite_node_id": node_id})

    # Covers this node's own threshold, its dependents, and the parent it no longer gates.
    affected_ids = [node_id, *await Prerequisite.list_dependent_ids([node_id])]
    if old_parent_id is not None:
        affected_ids.append(old_parent_id)
    await recompute_statuses(affected_ids)
    return await get_node(node_id)


async def remove_required_test(node_id: ObjectId) -> Node:
    node = await get_node(node_id)
    if node.required_test is None:
        raise ConflictError("This node doesn't require a test")
    await Node.update(node_id, {"required_test": None})
    # A rollup that was only waiting for its test completes now.
    await recompute_statuses([node_id])
    return await get_node(node_id)


async def archive_node(node_id: ObjectId) -> Node:
    node = await get_node(node_id)
    if node.status == NodeStatus.ARCHIVED:
        raise ConflictError("This node is already archived")
    if node.status == NodeStatus.IN_PROGRESS:
        raise ConflictError("A timer is running on this node; end it first")
    if await Node.find_one({"parent_id": node_id, "status": {"$ne": NodeStatus.ARCHIVED}}):
        raise ConflictError("Archive this node's children first")
    # Its links go, so nodes that waited on it aren't locked forever.
    dependent_ids = await Prerequisite.list_dependent_ids([node_id])
    await Prerequisite.delete_involving_nodes([node_id])
    await Node.update(node_id, {"status": NodeStatus.ARCHIVED})
    await recompute_statuses(dependent_ids)
    return await get_node(node_id)


# Deleting removes a node's evidence, questions, reviews and every test that drew on it; archiving keeps them.
async def delete_learning_records(node_ids: list[ObjectId]) -> None:
    knowledge_test_ids = await KnowledgeTest.distinct("_id", {"node_ids": {"$in": node_ids}})
    attempt_ids = await Attempt.distinct("_id", {"knowledge_test_id": {"$in": knowledge_test_ids}})
    # A review test's result also sits on other nodes, where its link would now lead nowhere.
    await Evidence.delete_many(
        {"$or": [{"node_id": {"$in": node_ids}}, {"attempt_id": {"$in": attempt_ids}}]}
    )
    await Attempt.delete_many({"_id": {"$in": attempt_ids}})
    await KnowledgeTest.delete_many({"_id": {"$in": knowledge_test_ids}})
    await Question.delete_many({"node_id": {"$in": node_ids}})
    await ReviewState.delete_many({"node_id": {"$in": node_ids}})


async def delete_node(node_id: ObjectId) -> None:
    await get_node(node_id)
    if await Node.find_one({"parent_id": node_id}) is not None:
        raise ConflictError("Delete or move this node's children first")
    dependent_ids = await Prerequisite.list_dependent_ids([node_id])
    await Prerequisite.delete_involving_nodes([node_id])
    await WorkSession.delete_many({"node_id": node_id})
    await delete_learning_records([node_id])
    await Node.delete(node_id)
    await recompute_statuses(dependent_ids)
