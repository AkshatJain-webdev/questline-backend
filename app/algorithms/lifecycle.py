from app.algorithms.unlock import is_rollup, is_unlocked
from app.models.node import Node, NodeStatus


def needs_test_pass(node: Node) -> bool:
    return node.required_test is not None and node.required_test.passed_at is None


def next_status(node: Node, prerequisite_nodes: list[Node]) -> NodeStatus:
    # Done never reverts, in_progress belongs to work sessions, and archived is final.
    if node.status not in (NodeStatus.LOCKED, NodeStatus.OPEN):
        return node.status
    if not is_unlocked(node, prerequisite_nodes):
        return NodeStatus.LOCKED

    # A rollup that requires a test stays open until the test is passed.
    if is_rollup(node, prerequisite_nodes) and not needs_test_pass(node):
        return NodeStatus.DONE
    return NodeStatus.OPEN
