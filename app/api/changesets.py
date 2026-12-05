from fastapi import APIRouter, status

from app.models.changeset import Changeset, ChangesetCreate
from app.models.common import PyObjectId
from app.services import changesets

router = APIRouter(prefix="/changesets", tags=["changesets"])


@router.get("")
async def list_changesets() -> list[Changeset]:
    return await changesets.list_changesets()


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_changeset(body: ChangesetCreate) -> Changeset:
    return await changesets.create_changeset(body.source, body.summary, body.ops)


@router.get("/{changeset_id}")
async def get_changeset(changeset_id: PyObjectId) -> Changeset:
    return await changesets.get_changeset(changeset_id)


@router.post("/{changeset_id}/reject")
async def reject_changeset(changeset_id: PyObjectId) -> Changeset:
    return await changesets.reject_changeset(changeset_id)


@router.post("/{changeset_id}/accept")
async def accept_changeset(changeset_id: PyObjectId) -> Changeset:
    return await changesets.accept_changeset(changeset_id)
