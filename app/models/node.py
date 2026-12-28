from datetime import datetime
from enum import StrEnum
from typing import Any, ClassVar

from pydantic import BaseModel, Field

from app.models.base import AppDBModel
from app.models.common import PyObjectId


class Focus(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    DEEP = "deep"


class NodeStatus(StrEnum):
    LOCKED = "locked"
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    # Taken off the roadmap through a changeset; keeps its work sessions.
    ARCHIVED = "archived"


class TimeDriftReason(StrEnum):
    ESTIMATE_OFF = "estimate_off"
    SLOW = "slow"


# A test the node must pass before it can be done.
class RequiredTest(BaseModel):
    knowledge_test_id: PyObjectId
    # When an attempt on it passed; empty until then.
    passed_at: datetime | None = None


class Node(AppDBModel):
    COLLECTION: ClassVar[str] = "nodes"

    # Human-readable id like "hld-caching-01", used in commit messages.
    slug: str
    goal_id: PyObjectId
    # Display tree only; has no effect on unlocking (that's Prerequisite).
    parent_id: PyObjectId | None = None
    title: str
    description: str
    # Output-based target the user self-reports against when ending a work session.
    done_criteria: str
    # Bonus work: the parent can complete without it (no auto-created Prerequisite).
    optional: bool = False
    # What this node is worth, once done, to anything that depends on it.
    score: int = 1
    required_test: RequiredTest | None = None
    # Unlocks once the done prerequisites' scores add up to this; None = all of them.
    required_open_score: int | None = None
    est_minutes: int
    # Total across every work session on this node, timed or logged by hand.
    consumed_minutes: int = 0
    # Why the time taken differed from est_minutes; asked for when the node is finished.
    time_drift_reason: TimeDriftReason | None = None
    # Energy and concentration needed, combined.
    focus: Focus
    # Controlled vocabulary shared across nodes; keywords are free-form.
    tags: list[str] = Field(default_factory=list)
    # Free-form, generated when the node is created.
    keywords: list[str] = Field(default_factory=list)
    # Vector of title + description + tags, for semantic search.
    embedding: list[float] | None = None
    status: NodeStatus = NodeStatus.LOCKED
    abandon_count: int = 0
    # Links to material for working on this node.
    resources: dict[str, Any] = Field(default_factory=dict)
    completed_at: datetime | None = None


# Slug and goal_id are permanent, so they can't be patched.
class NodeUpdate(BaseModel):
    parent_id: PyObjectId | None = None
    title: str | None = None
    description: str | None = None
    done_criteria: str | None = None
    optional: bool | None = None
    score: int | None = None
    required_open_score: int | None = None
    est_minutes: int | None = None
    focus: Focus | None = None
    tags: list[str] | None = None
    resources: dict[str, Any] | None = None
