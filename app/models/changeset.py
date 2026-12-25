from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, ClassVar, Literal

from bson import ObjectId
from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.models.base import AppDBModel
from app.models.common import MongoDate, PyObjectId
from app.models.node import Focus, NodeUpdate


def _check_key(value: str) -> str:
    if not value.startswith("$") or len(value) < 2:
        raise ValueError(f"{value!r} is not a key; keys start with $, e.g. $n1")
    return value


def _check_reference(value: str) -> str:
    if value.startswith("$"):
        return _check_key(value)
    if not ObjectId.is_valid(value):
        raise ValueError(f"{value!r} is neither an id nor a $key")
    return value


# Names a goal or node created earlier in the same changeset.
Key = Annotated[str, AfterValidator(_check_key)]
# An existing id, or a Key.
Reference = Annotated[str, AfterValidator(_check_reference)]


class NodeChanges(NodeUpdate):
    model_config = ConfigDict(extra="forbid")


# Stored as a plain dict so only the fields given are applied, the way PATCH applies them.
def _check_node_changes(changes: dict[str, Any]) -> dict[str, Any]:
    return NodeChanges.model_validate(changes).model_dump(mode="json", exclude_unset=True)


class ChangesetOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateGoalOperation(ChangesetOperation):
    op: Literal["create_goal"]
    key: Key
    title: str
    description: str
    color: str
    weekly_min_minutes: int = 120
    target_date: MongoDate | None = None

    def label(self) -> str:
        return f"create_goal {self.key}"


class CreateNodeOperation(ChangesetOperation):
    op: Literal["create_node"]
    key: Key
    goal: Reference
    parent: Reference | None = None
    slug: str
    title: str
    description: str
    done_criteria: str
    optional: bool = False
    score: int = 1
    est_minutes: int
    focus: Focus
    tags: list[str] = Field(default_factory=list)
    required_open_score: int | None = None
    resources: dict[str, Any] = Field(default_factory=dict)

    def label(self) -> str:
        return f"create_node {self.slug}"


class UpdateNodeOperation(ChangesetOperation):
    op: Literal["update_node"]
    node: PyObjectId
    changes: Annotated[dict[str, Any], AfterValidator(_check_node_changes)]

    def label(self) -> str:
        return f"update_node {self.node}"


class AddPrerequisiteOperation(ChangesetOperation):
    op: Literal["add_prerequisite"]
    node: Reference
    prerequisite_node: Reference

    def label(self) -> str:
        return f"add_prerequisite {self.node} needs {self.prerequisite_node}"


class RemovePrerequisiteOperation(ChangesetOperation):
    op: Literal["remove_prerequisite"]
    node: PyObjectId
    prerequisite_node: PyObjectId

    def label(self) -> str:
        return f"remove_prerequisite {self.node} needs {self.prerequisite_node}"


class ArchiveNodeOperation(ChangesetOperation):
    op: Literal["archive_node"]
    node: PyObjectId

    def label(self) -> str:
        return f"archive_node {self.node}"


Operation = Annotated[
    CreateGoalOperation
    | CreateNodeOperation
    | UpdateNodeOperation
    | AddPrerequisiteOperation
    | RemovePrerequisiteOperation
    | ArchiveNodeOperation,
    Field(discriminator="op"),
]


class ChangesetSource(StrEnum):
    USER = "user"
    MCP = "mcp"
    LLM = "llm"


class ChangesetStatus(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"


# What's sent to create a changeset, and what exporting a goal returns.
class ChangesetCreate(BaseModel):
    source: ChangesetSource
    summary: str
    ops: list[Operation] = Field(min_length=1)


# A batch of roadmap changes, reviewed on the Changesets page and applied all at once or not at all.
class Changeset(AppDBModel):
    COLLECTION: ClassVar[str] = "changesets"

    source: ChangesetSource
    summary: str
    # Applied in order; later ops can refer to keys created by earlier ones.
    ops: list[Operation]
    status: ChangesetStatus = ChangesetStatus.PENDING
    created_at: datetime
    decided_at: datetime | None = None
