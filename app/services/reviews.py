from datetime import UTC, datetime
from statistics import mean

from bson import ObjectId
from pydantic import BaseModel

from app.algorithms.reviews import first_review_state, rating_for_score, reviewed
from app.models.attempt import QuestionResult
from app.models.node import Node, NodeStatus
from app.models.review_state import ReviewState


class DueReview(BaseModel):
    node: Node
    review_state: ReviewState


async def create_review_state(node_id: ObjectId) -> None:
    await ReviewState.insert(first_review_state(node_id, datetime.now(UTC)))


# Most overdue first; archived nodes are off the roadmap, so they aren't reviewed.
async def list_due_reviews() -> list[DueReview]:
    due_states = await ReviewState.find(
        {"due_at": {"$lte": datetime.now(UTC)}}, sort=[("due_at", 1)]
    )
    nodes_by_id = {
        node.id: node
        for node in await Node.find({"_id": {"$in": [state.node_id for state in due_states]}})
    }
    return [
        DueReview(node=nodes_by_id[state.node_id], review_state=state)
        for state in due_states
        if state.node_id in nodes_by_id and nodes_by_id[state.node_id].status != NodeStatus.ARCHIVED
    ]


# Each covered node with a review state is rated on its own questions in the attempt.
async def record_attempt_reviews(
    results: list[QuestionResult], node_id_by_question_id: dict[ObjectId, ObjectId]
) -> None:
    scores_by_node_id: dict[ObjectId, list[float]] = {}
    for result in results:
        node_id = node_id_by_question_id[result.question_id]
        scores_by_node_id.setdefault(node_id, []).append(result.score or 0)
    now = datetime.now(UTC)
    for review_state in await ReviewState.find({"node_id": {"$in": list(scores_by_node_id)}}):
        node_score = mean(scores_by_node_id[review_state.node_id]) * 100
        await ReviewState.replace(reviewed(review_state, rating_for_score(node_score), now))
