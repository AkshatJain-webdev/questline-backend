from fastapi import APIRouter, status
from pydantic import BaseModel

from app.models.common import PyObjectId
from app.services import knowledge_tests
from app.services.knowledge_tests import AttemptDetail, KnowledgeTestDetail

router = APIRouter(prefix="/knowledge-tests", tags=["knowledge-tests"])


class KnowledgeTestCreate(BaseModel):
    node_id: PyObjectId
    # Makes this the test the node needs to pass before it's done.
    is_gate: bool = False


class AttemptCreate(BaseModel):
    # Question id to answer: the choice index for mcq, the text otherwise. Missing ones score 0.
    answers: dict[str, str]


@router.post("", status_code=status.HTTP_201_CREATED)
async def start_node_test(body: KnowledgeTestCreate) -> KnowledgeTestDetail:
    return await knowledge_tests.start_node_test(body.node_id, body.is_gate)


@router.post("/review", status_code=status.HTTP_201_CREATED)
async def start_review_test() -> KnowledgeTestDetail:
    return await knowledge_tests.start_review_test()


@router.get("/{knowledge_test_id}")
async def get_knowledge_test(knowledge_test_id: PyObjectId) -> KnowledgeTestDetail:
    return await knowledge_tests.get_knowledge_test(knowledge_test_id)


@router.post("/{knowledge_test_id}/attempts", status_code=status.HTTP_201_CREATED)
async def submit_attempt(knowledge_test_id: PyObjectId, body: AttemptCreate) -> AttemptDetail:
    return await knowledge_tests.submit_attempt(knowledge_test_id, body.answers)


@router.get("/attempts/{attempt_id}")
async def get_attempt(attempt_id: PyObjectId) -> AttemptDetail:
    return await knowledge_tests.get_attempt(attempt_id)
