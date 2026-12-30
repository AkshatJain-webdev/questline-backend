from typing import Any

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from app.models.changeset import Changeset
from app.models.common import PyObjectId
from app.models.evidence import Evidence
from app.models.node import Focus, Node, NodeUpdate
from app.services import changesets, evidence, nodes

router = APIRouter(prefix="/nodes", tags=["nodes"])


# Status is set by the server, never by the client.
class NodeCreate(BaseModel):
    slug: str
    goal_id: PyObjectId
    parent_id: PyObjectId | None = None
    title: str
    description: str
    done_criteria: str
    optional: bool = False
    score: int = 1
    required_open_score: int | None = None
    est_minutes: int
    focus: Focus
    tags: list[str] = Field(default_factory=list)
    resources: dict[str, Any] = Field(default_factory=dict)


@router.get("")
async def list_nodes() -> list[Node]:
    return await nodes.list_nodes()


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_node(body: NodeCreate) -> Node:
    return await nodes.create_node(Node.model_validate(body.model_dump()))


@router.patch("/{node_id}")
async def update_node(node_id: PyObjectId, body: NodeUpdate) -> Node:
    return await nodes.update_node(node_id, body.model_dump(exclude_unset=True))


@router.get("/{node_id}/evidence")
async def list_evidence(node_id: PyObjectId) -> list[Evidence]:
    return await evidence.list_evidence(node_id)


# Children of a node that keeps getting abandoned, proposed by the user's chosen model with their key.
@router.post("/{node_id}/split-proposal", status_code=status.HTTP_201_CREATED)
async def propose_split(node_id: PyObjectId) -> Changeset:
    return await changesets.propose_split(node_id)


@router.delete("/{node_id}/required-test")
async def remove_required_test(node_id: PyObjectId) -> Node:
    return await nodes.remove_required_test(node_id)


@router.delete("/{node_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_node(node_id: PyObjectId) -> None:
    await nodes.delete_node(node_id)
