from datetime import UTC, datetime
from typing import Literal

from bson import ObjectId
from pydantic import BaseModel, Field

from app.db import is_replica_set, transaction
from app.llm.client import complete_json
from app.models.changeset import (
    AddPrerequisiteOperation,
    ArchiveNodeOperation,
    Changeset,
    ChangesetSource,
    ChangesetStatus,
    CreateGoalOperation,
    CreateNodeOperation,
    Operation,
    RemovePrerequisiteOperation,
    UpdateNodeOperation,
)
from app.models.goal import Goal
from app.models.node import Focus, Node
from app.services.errors import AppError, ConflictError, InvalidError, NotFoundError
from app.services.goals import create_goal, get_goal
from app.services.nodes import archive_node, create_node, get_node, update_node
from app.services.prerequisites import add_prerequisite, remove_prerequisite
from app.services.user_settings import get_user_settings

EntityKind = Literal["goal", "node"]


# Walks the ops in order, as accepting will, so a key must be created before it's used.
async def _check_references(ops: list[Operation]) -> None:
    created_key_kinds: dict[str, EntityKind] = {}

    async def check(reference: str | ObjectId, kind: EntityKind) -> str | None:
        if isinstance(reference, str) and reference.startswith("$"):
            if created_key_kinds.get(reference) != kind:
                return f"{reference} isn't a {kind} created by an earlier op"
            return None
        model = Goal if kind == "goal" else Node
        if await model.get(ObjectId(reference)) is None:
            return f"{kind} {reference} not found"
        return None

    for index, op in enumerate(ops, start=1):
        problems: list[str | None] = []
        match op:
            case CreateGoalOperation() | CreateNodeOperation() if op.key in created_key_kinds:
                problems.append(f"key {op.key} is created twice")
            case CreateGoalOperation():
                created_key_kinds[op.key] = "goal"
            case CreateNodeOperation():
                problems.append(await check(op.goal, "goal"))
                if op.parent is not None:
                    problems.append(await check(op.parent, "node"))
                created_key_kinds[op.key] = "node"
            case UpdateNodeOperation():
                problems.append(await check(op.node, "node"))
                if op.changes.get("parent_id") is not None:
                    problems.append(await check(op.changes["parent_id"], "node"))
            case AddPrerequisiteOperation() | RemovePrerequisiteOperation():
                problems.append(await check(op.node, "node"))
                problems.append(await check(op.prerequisite_node, "node"))
            case ArchiveNodeOperation():
                problems.append(await check(op.node, "node"))
        found = [problem for problem in problems if problem is not None]
        if found:
            raise InvalidError(f"op {index} ({op.label()}): {'; '.join(found)}")


async def create_changeset(
    source: ChangesetSource, summary: str, ops: list[Operation]
) -> Changeset:
    await _check_references(ops)
    changeset = Changeset(source=source, summary=summary, ops=ops, created_at=datetime.now(UTC))
    return await Changeset.insert(changeset)


# Pending first, then decided ones; newest first within each.
async def list_changesets() -> list[Changeset]:
    changesets = await Changeset.find(sort=[("created_at", -1)])
    return sorted(changesets, key=lambda changeset: changeset.status != ChangesetStatus.PENDING)


async def get_changeset(changeset_id: ObjectId) -> Changeset:
    changeset = await Changeset.get(changeset_id)
    if changeset is None:
        raise NotFoundError(f"Changeset {changeset_id} not found")
    return changeset


async def reject_changeset(changeset_id: ObjectId) -> Changeset:
    changeset = await get_changeset(changeset_id)
    if changeset.status != ChangesetStatus.PENDING:
        raise ConflictError(f"This changeset was already {changeset.status}")
    rejected = changeset.model_copy(
        update={"status": ChangesetStatus.REJECTED, "decided_at": datetime.now(UTC)}
    )
    await Changeset.replace(rejected)
    return rejected


# Goes through the same services as the REST calls, so every rule is checked again on accept.
async def _apply_operation(op: Operation, ids_by_key: dict[str, ObjectId]) -> None:
    def resolve(reference: str) -> ObjectId:
        return ids_by_key[reference] if reference.startswith("$") else ObjectId(reference)

    match op:
        case CreateGoalOperation():
            goal = await create_goal(Goal.model_validate(op.model_dump(exclude={"op", "key"})))
            ids_by_key[op.key] = goal.id
        case CreateNodeOperation():
            node_fields = op.model_dump(exclude={"op", "key", "goal", "parent"})
            parent_id = resolve(op.parent) if op.parent is not None else None
            node = await create_node(
                Node.model_validate(
                    node_fields | {"goal_id": resolve(op.goal), "parent_id": parent_id}
                )
            )
            ids_by_key[op.key] = node.id
        case UpdateNodeOperation():
            await update_node(op.node, op.changes)
        case AddPrerequisiteOperation():
            await add_prerequisite(resolve(op.node), resolve(op.prerequisite_node))
        case RemovePrerequisiteOperation():
            await remove_prerequisite(op.node, op.prerequisite_node)
        case ArchiveNodeOperation():
            await archive_node(op.node)


async def accept_changeset(changeset_id: ObjectId) -> Changeset:
    changeset = await get_changeset(changeset_id)
    if changeset.status != ChangesetStatus.PENDING:
        raise ConflictError(f"This changeset was already {changeset.status}")
    if not await is_replica_set():
        raise ConflictError(
            "Accepting a changeset needs MongoDB running as a replica set; see the README"
        )

    accepted = changeset.model_copy(
        update={"status": ChangesetStatus.ACCEPTED, "decided_at": datetime.now(UTC)}
    )
    # Any failing op aborts the transaction, so nothing is half-applied and it stays pending.
    async with transaction():
        ids_by_key: dict[str, ObjectId] = {}
        for index, op in enumerate(changeset.ops, start=1):
            try:
                await _apply_operation(op, ids_by_key)
            except AppError as error:
                raise ConflictError(f"op {index} ({op.label()}): {error}") from None
        await Changeset.replace(accepted)
    return accepted


class ProposedChild(BaseModel):
    title: str
    description: str
    done_criteria: str
    est_minutes: int = Field(gt=0)
    focus: Focus


class SplitProposal(BaseModel):
    children: list[ProposedChild] = Field(min_length=2, max_length=4)


# Asks Claude, with the user's key, for smaller children; they arrive as a pending changeset.
async def propose_split(node_id: ObjectId) -> Changeset:
    node = await get_node(node_id)
    user_settings = await get_user_settings()
    if user_settings.llm_api_key is None:
        raise ConflictError(
            "Add your Claude API key in Settings, or ask an assistant connected to Questline "
            "to propose a split"
        )
    goal = await get_goal(node.goal_id)
    node_text = (
        f"Goal: {goal.title}\nNode: {node.title}\nDescription: {node.description}\n"
        f"Done criteria: {node.done_criteria}\nEstimate: {node.est_minutes} minutes\n"
        f"Focus: {node.focus}\nAbandoned {node.abandon_count} times"
    )
    proposal = await complete_json(
        "split_node",
        "split_node_v1",
        node_text,
        SplitProposal,
        user_settings.llm_api_key,
        user_settings.current_llm_model,
        user_settings.llm_monthly_cap_usd,
    )
    ops: list[Operation] = [
        CreateNodeOperation(
            op="create_node",
            key=f"$part{number}",
            goal=str(node.goal_id),
            parent=str(node.id),
            slug=f"{node.slug}-part-{number}",
            title=child.title,
            description=child.description,
            done_criteria=child.done_criteria,
            est_minutes=child.est_minutes,
            focus=child.focus,
            tags=node.tags,
        )
        for number, child in enumerate(proposal.children, start=1)
    ]
    return await create_changeset(ChangesetSource.LLM, f"Split {node.title}", ops)
