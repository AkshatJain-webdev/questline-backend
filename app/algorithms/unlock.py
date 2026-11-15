from collections import defaultdict

from bson import ObjectId

from app.models.node import Node, NodeStatus
from app.models.prerequisite import Prerequisite


def required_score(node: Node, prerequisite_nodes: list[Node]) -> int:
    # None means "all of them", so with no prerequisites at all a node is open.
    if node.required_open_score is None:
        return sum(prerequisite.score for prerequisite in prerequisite_nodes)
    return node.required_open_score


def is_unlocked(node: Node, prerequisite_nodes: list[Node]) -> bool:
    done_score = sum(
        prerequisite.score
        for prerequisite in prerequisite_nodes
        if prerequisite.status == NodeStatus.DONE
    )
    return done_score >= required_score(node, prerequisite_nodes)


# A rollup has no work of its own: it's done the moment its children unlock it.
def is_rollup(node: Node, prerequisite_nodes: list[Node]) -> bool:
    return any(
        prerequisite.parent_id == node.id and not prerequisite.optional
        for prerequisite in prerequisite_nodes
    )


# Per candidate: locked nodes that finishing it brings closer to opening, with the score each lacks.
def remaining_gaps_if_done(
    candidates: list[Node], nodes: list[Node], prerequisites: list[Prerequisite]
) -> dict[ObjectId, dict[ObjectId, int]]:
    nodes_by_id = {node.id: node for node in nodes}
    prerequisite_ids_by_node_id: dict[ObjectId, list[ObjectId]] = defaultdict(list)
    dependent_ids_by_node_id: dict[ObjectId, list[ObjectId]] = defaultdict(list)
    for prerequisite in prerequisites:
        prerequisite_ids_by_node_id[prerequisite.node_id].append(prerequisite.prerequisite_node_id)
        dependent_ids_by_node_id[prerequisite.prerequisite_node_id].append(prerequisite.node_id)

    gaps_by_candidate_id: dict[ObjectId, dict[ObjectId, int]] = {}
    for candidate in candidates:
        pretend_done_ids = {candidate.id}
        to_visit = [candidate.id]
        gaps: dict[ObjectId, int] = {}
        while to_visit:
            done_id = to_visit.pop()
            for dependent_id in dependent_ids_by_node_id[done_id]:
                dependent = nodes_by_id[dependent_id]
                if dependent.status != NodeStatus.LOCKED or dependent_id in pretend_done_ids:
                    continue
                prerequisite_nodes = [
                    nodes_by_id[prerequisite_id]
                    for prerequisite_id in prerequisite_ids_by_node_id[dependent_id]
                ]
                done_score = sum(
                    prerequisite.score
                    for prerequisite in prerequisite_nodes
                    if prerequisite.status == NodeStatus.DONE or prerequisite.id in pretend_done_ids
                )
                # Rechecked if another of its prerequisites completes later in the walk.
                gaps[dependent_id] = max(
                    0, required_score(dependent, prerequisite_nodes) - done_score
                )
                # A rollup that would open completes too, so its own dependents move closer.
                if gaps[dependent_id] == 0 and is_rollup(dependent, prerequisite_nodes):
                    pretend_done_ids.add(dependent_id)
                    to_visit.append(dependent_id)
        gaps_by_candidate_id[candidate.id] = gaps
    return gaps_by_candidate_id


# A node that would open counts 1; one still missing a point counts 0.5, and so on.
def unlock_value(remaining_gaps: dict[ObjectId, int]) -> float:
    return sum(1 / (1 + gap) for gap in remaining_gaps.values())
