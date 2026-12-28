import random

from bson import ObjectId

from app.models.node import Node
from app.models.question import Question

QUESTIONS_PER_NODE_TEST = 8
# With a saved key, a node with fewer unused questions than this gets a fresh batch.
MIN_UNUSED_QUESTIONS = 4
REVIEW_TEST_MAX_NODES = 5
REVIEW_QUESTIONS_PER_NODE = 2


# A node with children is tested through its leaf descendants; a parent has no material of its own.
def covered_node_ids(root: Node, goal_nodes: list[Node]) -> list[ObjectId]:
    children_by_parent_id: dict[ObjectId, list[Node]] = {}
    for node in goal_nodes:
        if node.parent_id is not None:
            children_by_parent_id.setdefault(node.parent_id, []).append(node)

    leaf_ids: list[ObjectId] = []
    to_visit = [root]
    while to_visit:
        current = to_visit.pop()
        children = children_by_parent_id.get(current.id, [])
        if children:
            to_visit.extend(children)
        else:
            leaf_ids.append(current.id)
    return leaf_ids


# Takes one question from each node in turn, least used first, so every node is covered.
def choose_questions(
    questions: list[Question], node_ids: list[ObjectId], count: int, rng: random.Random
) -> list[Question]:
    queues: list[list[Question]] = []
    for node_id in node_ids:
        node_questions = [question for question in questions if question.node_id == node_id]
        # Shuffled first, so the stable sort leaves equally used questions in random order.
        rng.shuffle(node_questions)
        node_questions.sort(key=lambda question: question.times_used)
        queues.append(node_questions)
    rng.shuffle(queues)

    chosen: list[Question] = []
    while len(chosen) < count and any(queues):
        for queue in queues:
            if queue and len(chosen) < count:
                chosen.append(queue.pop(0))
    return chosen
