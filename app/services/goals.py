from datetime import UTC, datetime
from typing import Any

from bson import ObjectId
from pydantic import BaseModel, ValidationError

from app.models.changeset import (
    AddPrerequisiteOperation,
    ChangesetCreate,
    ChangesetSource,
    CreateGoalOperation,
    CreateNodeOperation,
    Operation,
)
from app.models.goal import Goal
from app.models.node import Node, NodeStatus
from app.models.prerequisite import Prerequisite
from app.models.work_session import WorkSession
from app.services.errors import InvalidError, NotFoundError
from app.services.lifecycle import recompute_statuses
from app.services.nodes import delete_learning_records
from app.services.readiness import GoalReadiness, get_readiness_by_goal_id
from app.services.work_sessions import get_goal_activity


async def create_goal(goal: Goal) -> Goal:
    return await Goal.insert(goal)


async def get_goal(goal_id: ObjectId) -> Goal:
    goal = await Goal.get(goal_id)
    if goal is None:
        raise NotFoundError(f"Goal {goal_id} not found")
    return goal


async def list_goals() -> list[Goal]:
    return await Goal.find()


class GoalOverview(BaseModel):
    goal: Goal
    days_idle: int
    minutes_last_week: int
    open_nodes: int
    done_nodes: int
    # Archived nodes aren't counted.
    total_nodes: int
    readiness: GoalReadiness | None


async def get_overview() -> list[GoalOverview]:
    goals = await Goal.find()
    nodes = await Node.find({"status": {"$ne": NodeStatus.ARCHIVED}})
    activity_by_goal_id = await get_goal_activity([goal.id for goal in goals], datetime.now(UTC))
    readiness_by_goal_id = await get_readiness_by_goal_id()
    overviews = []
    for goal in goals:
        goal_nodes = [node for node in nodes if node.goal_id == goal.id]
        overviews.append(
            GoalOverview(
                goal=goal,
                days_idle=activity_by_goal_id[goal.id].days_idle,
                minutes_last_week=activity_by_goal_id[goal.id].minutes_last_week,
                open_nodes=sum(node.status == NodeStatus.OPEN for node in goal_nodes),
                done_nodes=sum(node.status == NodeStatus.DONE for node in goal_nodes),
                total_nodes=len(goal_nodes),
                readiness=readiness_by_goal_id.get(goal.id),
            )
        )
    return overviews


class GoalTree(BaseModel):
    goal: Goal
    nodes: list[Node]
    # Includes edges to or from other goals' nodes.
    prerequisites: list[Prerequisite]


async def get_goal_tree(goal_id: ObjectId) -> GoalTree:
    goal = await get_goal(goal_id)
    nodes = await Node.find({"goal_id": goal_id})
    prerequisites = await Prerequisite.list_involving_nodes([node.id for node in nodes])
    return GoalTree(goal=goal, nodes=nodes, prerequisites=prerequisites)


async def update_goal(goal_id: ObjectId, changes: dict[str, Any]) -> Goal:
    current = await get_goal(goal_id)
    try:
        updated = Goal.model_validate(current.model_dump() | changes)
    except ValidationError as error:
        raise InvalidError.from_validation_error(error) from None
    await Goal.replace(updated)
    return updated


async def delete_goal(goal_id: ObjectId) -> None:
    await get_goal(goal_id)
    node_ids = await Node.distinct("_id", {"goal_id": goal_id})
    # Prerequisites can cross goals, so nodes elsewhere may unlock once these are gone.
    dependent_ids = await Prerequisite.list_dependent_ids(node_ids)
    await Prerequisite.delete_involving_nodes(node_ids)
    await WorkSession.delete_many({"node_id": {"$in": node_ids}})
    await delete_learning_records(node_ids)
    await Node.delete_many({"goal_id": goal_id})
    await Goal.delete(goal_id)
    await recompute_statuses(dependent_ids)


# The goal's roadmap as a changeset that recreates it, without progress or history.
async def export_goal(goal_id: ObjectId) -> ChangesetCreate:
    goal = await get_goal(goal_id)
    nodes = await Node.find({"goal_id": goal_id, "status": {"$ne": NodeStatus.ARCHIVED}})
    nodes_by_id = {node.id: node for node in nodes}

    def depth(node: Node) -> int:
        return 0 if node.parent_id is None else 1 + depth(nodes_by_id[node.parent_id])

    ops: list[Operation] = [
        CreateGoalOperation(
            op="create_goal",
            key="$goal",
            title=goal.title,
            description=goal.description,
            color=goal.color,
            weekly_min_minutes=goal.weekly_min_minutes,
            target_date=goal.target_date,
        )
    ]
    # Parents first, since a node's parent key must exist before the node.
    for node in sorted(nodes, key=lambda node: (depth(node), node.slug)):
        parent_key = None if node.parent_id is None else f"${nodes_by_id[node.parent_id].slug}"
        ops.append(
            CreateNodeOperation(
                op="create_node",
                key=f"${node.slug}",
                goal="$goal",
                parent=parent_key,
                slug=node.slug,
                title=node.title,
                description=node.description,
                done_criteria=node.done_criteria,
                optional=node.optional,
                score=node.score,
                est_minutes=node.est_minutes,
                focus=node.focus,
                tags=node.tags,
                required_open_score=node.required_open_score,
                resources=node.resources,
            )
        )

    for prerequisite in await Prerequisite.list_involving_nodes(list(nodes_by_id)):
        node = nodes_by_id.get(prerequisite.node_id)
        prerequisite_node = nodes_by_id.get(prerequisite.prerequisite_node_id)
        # Links to other goals are dropped, since those goals may not exist where it's imported.
        if node is None or prerequisite_node is None:
            continue
        # create_node adds this one itself.
        if prerequisite_node.parent_id == node.id and not prerequisite_node.optional:
            continue
        ops.append(
            AddPrerequisiteOperation(
                op="add_prerequisite",
                node=f"${node.slug}",
                prerequisite_node=f"${prerequisite_node.slug}",
            )
        )

    return ChangesetCreate(source=ChangesetSource.USER, summary=f"Import {goal.title}", ops=ops)
