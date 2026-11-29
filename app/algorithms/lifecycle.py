from app.algorithms.unlock import is_rollup, is_unlocked
from app.models.node import Node, NodeStatus


def next_status(node: Node, prerequisite_nodes: list[Node]) -> NodeStatus:
    # Done never reverts, in_progress belongs to work sessions, and archived is final.
    if node.status not in (NodeStatus.LOCKED, NodeStatus.OPEN):
        return node.status
    if not is_unlocked(node, prerequisite_nodes):
        return NodeStatus.LOCKED

    return NodeStatus.DONE if is_rollup(node, prerequisite_nodes) else NodeStatus.OPEN
