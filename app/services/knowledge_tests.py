import random
from datetime import UTC, datetime

from bson import ObjectId
from pydantic import BaseModel

from app.algorithms.knowledge_tests import (
    QUESTIONS_PER_NODE_TEST,
    choose_questions,
    covered_node_ids,
)
from app.models.common import PyObjectId
from app.models.knowledge_test import KnowledgeTest, KnowledgeTestScope
from app.models.node import Node, NodeStatus
from app.models.question import Question, QuestionAuthor, QuestionContent, QuestionType
from app.services.errors import ConflictError, NotFoundError
from app.services.nodes import get_node


# A question as the test taker sees it: no answers or rubric.
class TestQuestion(BaseModel):
    id: PyObjectId
    node_id: PyObjectId
    type: QuestionType
    prompt: str
    difficulty: int
    choices: list[str] | None


class KnowledgeTestDetail(BaseModel):
    knowledge_test: KnowledgeTest
    questions: list[TestQuestion]


async def add_questions(
    node_id: ObjectId, contents: list[QuestionContent], author: QuestionAuthor
) -> list[Question]:
    await get_node(node_id)
    questions = [
        Question(node_id=node_id, created_by=author, **content.model_dump()) for content in contents
    ]
    for question in questions:
        await Question.insert(question)
    return questions


async def _detail(knowledge_test: KnowledgeTest) -> KnowledgeTestDetail:
    questions_by_id = {
        question.id: question
        for question in await Question.find({"_id": {"$in": knowledge_test.question_ids}})
    }
    return KnowledgeTestDetail(
        knowledge_test=knowledge_test,
        questions=[
            TestQuestion.model_validate(questions_by_id[question_id].model_dump())
            for question_id in knowledge_test.question_ids
        ],
    )


async def start_node_test(node_id: ObjectId) -> KnowledgeTestDetail:
    root = await get_node(node_id)
    goal_nodes = await Node.find({"goal_id": root.goal_id, "status": {"$ne": NodeStatus.ARCHIVED}})
    node_ids = covered_node_ids(root, goal_nodes)
    questions = await Question.find({"node_id": {"$in": node_ids}})

    nodes_with_questions = {question.node_id for question in questions}
    missing_slugs = [
        node.slug
        for node in goal_nodes
        if node.id in node_ids and node.id not in nodes_with_questions
    ]
    if missing_slugs:
        raise ConflictError(
            f"No questions yet for {', '.join(sorted(missing_slugs))}. Ask an assistant "
            "connected to Questline to write questions for them."
        )

    chosen = choose_questions(questions, node_ids, QUESTIONS_PER_NODE_TEST, random.Random())
    for question in chosen:
        await Question.update(question.id, {"times_used": question.times_used + 1})
    knowledge_test = KnowledgeTest(
        scope=KnowledgeTestScope.NODE,
        root_node_id=root.id,
        node_ids=node_ids,
        question_ids=[question.id for question in chosen],
        created_at=datetime.now(UTC),
    )
    return await _detail(await KnowledgeTest.insert(knowledge_test))


async def get_knowledge_test(knowledge_test_id: ObjectId) -> KnowledgeTestDetail:
    knowledge_test = await KnowledgeTest.get(knowledge_test_id)
    if knowledge_test is None:
        raise NotFoundError(f"Test {knowledge_test_id} not found")
    return await _detail(knowledge_test)
