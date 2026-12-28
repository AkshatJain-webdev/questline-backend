from datetime import datetime
from statistics import mean

from bson import ObjectId

from app.algorithms.reviews import retrievability
from app.models.node import Node, NodeStatus
from app.models.review_state import ReviewState

# Readiness stops here until the goal's top-level required tests are passed.
UNTESTED_CAP = 60
# An untested node that's done counts as half mastered.
UNTESTED_DONE_MASTERY = 0.5


# Leaf nodes the goal needs: no children, and neither they nor an ancestor is optional.
def required_leaves(goal_nodes: list[Node]) -> list[Node]:
    nodes_by_id = {node.id: node for node in goal_nodes}
    parent_ids = {node.parent_id for node in goal_nodes if node.parent_id is not None}

    def is_required(node: Node) -> bool:
        current: Node | None = node
        while current is not None:
            if current.optional:
                return False
            current = nodes_by_id.get(current.parent_id) if current.parent_id else None
        return True

    return [node for node in goal_nodes if node.id not in parent_ids and is_required(node)]


def coverage(leaves: list[Node]) -> float:
    total_minutes = sum(node.est_minutes for node in leaves)
    if total_minutes == 0:
        return 0.0
    done_minutes = sum(node.est_minutes for node in leaves if node.status == NodeStatus.DONE)
    return done_minutes / total_minutes


# Latest test score, faded by how likely the node is still remembered.
def mastery(
    leaves: list[Node],
    latest_scores: dict[ObjectId, float],
    review_states_by_node_id: dict[ObjectId, ReviewState],
    now: datetime,
) -> float:
    if not leaves:
        return 0.0
    values = []
    for node in leaves:
        if node.id not in latest_scores:
            values.append(UNTESTED_DONE_MASTERY if node.status == NodeStatus.DONE else 0.0)
            continue
        review_state = review_states_by_node_id.get(node.id)
        remembered = retrievability(review_state, now) if review_state else 1.0
        values.append(latest_scores[node.id] * remembered)
    return mean(values)


def is_capped(goal_nodes: list[Node]) -> bool:
    return any(
        node.parent_id is None
        and node.required_test is not None
        and node.required_test.passed_at is None
        for node in goal_nodes
    )


def readiness(goal_coverage: float, goal_mastery: float, capped: bool) -> int:
    score = round(100 * (0.5 * goal_coverage + 0.5 * goal_mastery))
    return min(score, UNTESTED_CAP) if capped else score
