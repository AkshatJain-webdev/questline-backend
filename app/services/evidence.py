from datetime import UTC, datetime

from bson import ObjectId

from app.models.attempt import Attempt
from app.models.evidence import Evidence, EvidenceKind
from app.models.knowledge_test import KnowledgeTest
from app.services.errors import InvalidError, NotFoundError
from app.services.nodes import get_node


# Newest first.
async def list_evidence(node_id: ObjectId) -> list[Evidence]:
    await get_node(node_id)
    return await Evidence.find({"node_id": node_id}, sort=[("created_at", -1)])


# A link, with text as its label, or a note when there's no link.
async def add_evidence(node_id: ObjectId, url: str | None, text: str) -> Evidence:
    await get_node(node_id)
    text = text.strip()
    if url is None and text == "":
        raise InvalidError("Give a link or a note")
    return await Evidence.insert(
        Evidence(
            node_id=node_id,
            kind=EvidenceKind.NOTE if url is None else EvidenceKind.URL,
            url=url,
            text=text,
            created_at=datetime.now(UTC),
        )
    )


# Goes on the node the test was started from, or on every node a review test covered.
async def attach_graded_attempt(attempt: Attempt, knowledge_test: KnowledgeTest) -> None:
    assert attempt.grade is not None
    if knowledge_test.root_node_id is not None:
        node_ids = [knowledge_test.root_node_id]
    else:
        node_ids = knowledge_test.node_ids
    result = "passed" if attempt.grade.passed else "not passed"
    for node_id in node_ids:
        await Evidence.insert(
            Evidence(
                node_id=node_id,
                kind=EvidenceKind.TEST,
                text=f"Scored {attempt.grade.score}, {result}",
                attempt_id=attempt.id,
                created_at=attempt.grade.graded_at,
            )
        )


async def delete_evidence(evidence_id: ObjectId) -> None:
    if not await Evidence.delete(evidence_id):
        raise NotFoundError(f"Evidence {evidence_id} not found")
