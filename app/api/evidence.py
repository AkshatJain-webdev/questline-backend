from fastapi import APIRouter, status
from pydantic import BaseModel, HttpUrl

from app.models.common import PyObjectId
from app.models.evidence import Evidence
from app.services import evidence

router = APIRouter(prefix="/evidence", tags=["evidence"])


# The app shows url as a link, so only http and https are accepted.
class EvidenceCreate(BaseModel):
    node_id: PyObjectId
    url: HttpUrl | None = None
    text: str = ""


@router.post("", status_code=status.HTTP_201_CREATED)
async def add_evidence(body: EvidenceCreate) -> Evidence:
    url = None if body.url is None else str(body.url)
    return await evidence.add_evidence(body.node_id, url, body.text)


@router.delete("/{evidence_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_evidence(evidence_id: PyObjectId) -> None:
    await evidence.delete_evidence(evidence_id)
