from fastapi import APIRouter, status
from pydantic import BaseModel

from app.models.common import PyObjectId
from app.services import knowledge_tests
from app.services.knowledge_tests import KnowledgeTestDetail

router = APIRouter(prefix="/knowledge-tests", tags=["knowledge-tests"])


class KnowledgeTestCreate(BaseModel):
    node_id: PyObjectId


@router.post("", status_code=status.HTTP_201_CREATED)
async def start_node_test(body: KnowledgeTestCreate) -> KnowledgeTestDetail:
    return await knowledge_tests.start_node_test(body.node_id)


@router.get("/{knowledge_test_id}")
async def get_knowledge_test(knowledge_test_id: PyObjectId) -> KnowledgeTestDetail:
    return await knowledge_tests.get_knowledge_test(knowledge_test_id)
