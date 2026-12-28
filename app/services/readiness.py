from datetime import UTC, datetime

from bson import ObjectId
from pydantic import BaseModel

from app.algorithms.readiness import coverage, is_capped, mastery, readiness, required_leaves
from app.models.attempt import Attempt
from app.models.node import Node, NodeStatus
from app.models.question import Question
from app.models.review_state import ReviewState


class GoalReadiness(BaseModel):
    # 0 to 100; empty when the goal has no required nodes.
    readiness: int | None
    coverage: float
    mastery: float
    # Held at 60 until the goal's top-level required tests are passed.
    capped: bool


# Each node's share of points in the most recent graded attempt that covered it.
async def _latest_scores() -> dict[ObjectId, float]:
    attempts = await Attempt.find({"grade": {"$ne": None}}, sort=[("grade.graded_at", -1)])
    question_ids = [result.question_id for attempt in attempts for result in attempt.results]
    node_id_by_question_id = {
        question.id: question.node_id
        for question in await Question.find({"_id": {"$in": question_ids}})
    }
    latest: dict[ObjectId, float] = {}
    for attempt in attempts:
        scores_by_node_id: dict[ObjectId, list[float]] = {}
        for result in attempt.results:
            node_id = node_id_by_question_id.get(result.question_id)
            if node_id is not None:
                scores_by_node_id.setdefault(node_id, []).append(result.score or 0)
        for node_id, scores in scores_by_node_id.items():
            latest.setdefault(node_id, sum(scores) / len(scores))
    return latest


async def get_readiness_by_goal_id() -> dict[ObjectId, GoalReadiness]:
    now = datetime.now(UTC)
    nodes = await Node.find({"status": {"$ne": NodeStatus.ARCHIVED}})
    latest_scores = await _latest_scores()
    review_states_by_node_id = {state.node_id: state for state in await ReviewState.find()}
    nodes_by_goal_id: dict[ObjectId, list[Node]] = {}
    for node in nodes:
        nodes_by_goal_id.setdefault(node.goal_id, []).append(node)

    readiness_by_goal_id = {}
    for goal_id, goal_nodes in nodes_by_goal_id.items():
        leaves = required_leaves(goal_nodes)
        goal_coverage = coverage(leaves)
        goal_mastery = mastery(leaves, latest_scores, review_states_by_node_id, now)
        capped = is_capped(goal_nodes)
        readiness_by_goal_id[goal_id] = GoalReadiness(
            readiness=readiness(goal_coverage, goal_mastery, capped) if leaves else None,
            coverage=round(goal_coverage, 3),
            mastery=round(goal_mastery, 3),
            capped=capped,
        )
    return readiness_by_goal_id
