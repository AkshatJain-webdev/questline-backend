from datetime import UTC, datetime
from typing import Literal

from bson import ObjectId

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
from app.models.node import Node
from app.services.errors import ConflictError, InvalidError, NotFoundError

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
