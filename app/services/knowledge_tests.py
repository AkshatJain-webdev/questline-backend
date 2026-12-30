import asyncio
import json
import random
from datetime import UTC, datetime

from bson import ObjectId
from pydantic import BaseModel, Field

from app.algorithms.grading import attempt_score, grade_in_code, weakest_node_ids
from app.algorithms.knowledge_tests import (
    MIN_UNUSED_QUESTIONS,
    QUESTIONS_PER_NODE_TEST,
    REVIEW_QUESTIONS_PER_NODE,
    REVIEW_TEST_MAX_NODES,
    choose_questions,
    covered_node_ids,
)
from app.llm.client import complete_json
from app.models.attempt import Attempt, AttemptGrade, QuestionResult
from app.models.common import PyObjectId
from app.models.goal import Goal
from app.models.knowledge_test import KnowledgeTest, KnowledgeTestScope
from app.models.node import Node, NodeStatus, RequiredTest
from app.models.question import Question, QuestionAuthor, QuestionContent, QuestionType
from app.models.user_settings import UserSettings
from app.services.errors import AppError, ConflictError, InvalidError, NotFoundError
from app.services.evidence import attach_graded_attempt
from app.services.lifecycle import recompute_statuses
from app.services.nodes import get_node
from app.services.reviews import list_due_reviews, record_attempt_reviews
from app.services.user_settings import get_user_settings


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


# A graded question with everything needed to learn from it.
class QuestionReview(BaseModel):
    question: Question
    node_title: str
    result: QuestionResult


class WeakNode(BaseModel):
    id: PyObjectId
    slug: str
    title: str


class AttemptDetail(BaseModel):
    attempt: Attempt
    knowledge_test: KnowledgeTest
    questions: list[QuestionReview]
    # Empty until every answer has a grade.
    weakest_nodes: list[WeakNode]


# An explain answer waiting for the user's assistant to grade it.
class UngradedAnswer(BaseModel):
    question_id: PyObjectId
    node_slug: str
    prompt: str
    rubric: str
    answer: str


class UngradedAttempt(BaseModel):
    attempt_id: PyObjectId
    answers: list[UngradedAnswer]


class AnswerGrade(BaseModel):
    question_id: PyObjectId
    score: float = Field(ge=0, le=1)
    feedback: str


class GeneratedQuestions(BaseModel):
    questions: list[QuestionContent]


class LlmGrades(BaseModel):
    grades: list[AnswerGrade]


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


async def _generate_questions(
    node: Node, goal: Goal, user_settings: UserSettings
) -> list[Question]:
    assert user_settings.llm_api_key is not None
    node_text = (
        f"Goal: {goal.title}\nNode: {node.title}\nDescription: {node.description}\n"
        f"Done criteria: {node.done_criteria}\nTags: {', '.join(node.tags) or 'none'}"
    )
    generated = await complete_json(
        "generate_questions",
        "generate_questions_v1",
        node_text,
        GeneratedQuestions,
        user_settings.llm_api_key,
        user_settings.current_llm_model,
        user_settings.llm_monthly_cap_usd,
    )
    return await add_questions(node.id, generated.questions, QuestionAuthor.LLM)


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


# Generates questions for nodes running low when a key is saved; every node must end up with some.
async def _ensure_questions(nodes: list[Node]) -> list[Question]:
    node_ids = [node.id for node in nodes]
    questions = await Question.find({"node_id": {"$in": node_ids}})

    user_settings = await get_user_settings()
    if user_settings.llm_api_key is not None:
        goals_by_id = {
            goal.id: goal
            for goal in await Goal.find({"_id": {"$in": [node.goal_id for node in nodes]}})
        }
        nodes_running_low = [
            node
            for node in nodes
            if sum(
                question.node_id == node.id and question.times_used == 0 for question in questions
            )
            < MIN_UNUSED_QUESTIONS
        ]
        generated = await asyncio.gather(
            *(
                _generate_questions(node, goals_by_id[node.goal_id], user_settings)
                for node in nodes_running_low
            )
        )
        questions += [question for node_questions in generated for question in node_questions]

    nodes_with_questions = {question.node_id for question in questions}
    missing_slugs = [node.slug for node in nodes if node.id not in nodes_with_questions]
    if missing_slugs:
        raise ConflictError(
            f"No questions yet for {', '.join(sorted(missing_slugs))}. Add your Claude API key "
            "in Settings, or ask an assistant connected to Questline to write questions for them."
        )
    return questions


async def _create_test(
    scope: KnowledgeTestScope,
    root_node_id: ObjectId | None,
    node_ids: list[ObjectId],
    chosen: list[Question],
    is_gate: bool,
) -> KnowledgeTest:
    for question in chosen:
        await Question.update(question.id, {"times_used": question.times_used + 1})
    knowledge_test = KnowledgeTest(
        scope=scope,
        root_node_id=root_node_id,
        node_ids=node_ids,
        question_ids=[question.id for question in chosen],
        is_gate=is_gate,
        created_at=datetime.now(UTC),
    )
    return await KnowledgeTest.insert(knowledge_test)


async def start_node_test(node_id: ObjectId, is_gate: bool) -> KnowledgeTestDetail:
    root = await get_node(node_id)
    if is_gate and root.required_test is not None:
        raise ConflictError("This node already requires a test")
    if is_gate and root.status in (NodeStatus.DONE, NodeStatus.ARCHIVED):
        raise ConflictError(f"A {root.status} node can't start requiring a test")
    goal_nodes = await Node.find({"goal_id": root.goal_id, "status": {"$ne": NodeStatus.ARCHIVED}})
    node_ids = covered_node_ids(root, goal_nodes)
    questions = await _ensure_questions([node for node in goal_nodes if node.id in node_ids])
    chosen = choose_questions(questions, node_ids, QUESTIONS_PER_NODE_TEST, random.Random())
    knowledge_test = await _create_test(KnowledgeTestScope.NODE, root.id, node_ids, chosen, is_gate)
    if is_gate:
        required_test = RequiredTest(knowledge_test_id=knowledge_test.id)
        await Node.update(root.id, {"required_test": required_test.model_dump()})
    return await _detail(knowledge_test)


async def start_review_test() -> KnowledgeTestDetail:
    due_nodes = [due.node for due in await list_due_reviews()][:REVIEW_TEST_MAX_NODES]
    if not due_nodes:
        raise ConflictError("No reviews are due")
    node_ids = [node.id for node in due_nodes]
    questions = await _ensure_questions(due_nodes)
    count = REVIEW_QUESTIONS_PER_NODE * len(due_nodes)
    chosen = choose_questions(questions, node_ids, count, random.Random())
    knowledge_test = await _create_test(KnowledgeTestScope.REVIEW, None, node_ids, chosen, False)
    return await _detail(knowledge_test)


async def get_knowledge_test(knowledge_test_id: ObjectId) -> KnowledgeTestDetail:
    knowledge_test = await KnowledgeTest.get(knowledge_test_id)
    if knowledge_test is None:
        raise NotFoundError(f"Test {knowledge_test_id} not found")
    return await _detail(knowledge_test)


async def _get_attempt(attempt_id: ObjectId) -> Attempt:
    attempt = await Attempt.get(attempt_id)
    if attempt is None:
        raise NotFoundError(f"Attempt {attempt_id} not found")
    return attempt


async def _attempt_detail(attempt: Attempt) -> AttemptDetail:
    knowledge_test = await KnowledgeTest.get(attempt.knowledge_test_id)
    assert knowledge_test is not None
    questions_by_id = {
        question.id: question
        for question in await Question.find({"_id": {"$in": knowledge_test.question_ids}})
    }
    nodes_by_id = {
        node.id: node for node in await Node.find({"_id": {"$in": knowledge_test.node_ids}})
    }
    weakest_nodes = []
    if attempt.grade is not None:
        node_id_by_question_id = {
            question.id: question.node_id for question in questions_by_id.values()
        }
        weakest_nodes = [
            WeakNode(id=node_id, slug=nodes_by_id[node_id].slug, title=nodes_by_id[node_id].title)
            for node_id in weakest_node_ids(attempt.results, node_id_by_question_id)
        ]
    return AttemptDetail(
        attempt=attempt,
        knowledge_test=knowledge_test,
        questions=[
            QuestionReview(
                question=questions_by_id[result.question_id],
                node_title=nodes_by_id[questions_by_id[result.question_id].node_id].title,
                result=result,
            )
            for result in attempt.results
        ],
        weakest_nodes=weakest_nodes,
    )


# Scores the attempt once every answer has a grade; until then it stays ungraded.
async def _save_attempt(attempt: Attempt, knowledge_test: KnowledgeTest) -> Attempt:
    if all(result.score is not None for result in attempt.results):
        score = attempt_score(attempt.results)
        grade = AttemptGrade(
            score=score, passed=score >= knowledge_test.pass_mark, graded_at=datetime.now(UTC)
        )
        attempt = attempt.model_copy(update={"grade": grade})
    await Attempt.replace(attempt)
    if attempt.grade is None:
        return attempt

    await attach_graded_attempt(attempt, knowledge_test)
    questions = await Question.find({"_id": {"$in": knowledge_test.question_ids}})
    await record_attempt_reviews(
        attempt.results, {question.id: question.node_id for question in questions}
    )
    # Passing the test a node requires lets it be finished, and completes a waiting rollup.
    root = await Node.get(knowledge_test.root_node_id) if knowledge_test.root_node_id else None
    required_test = root.required_test if root is not None else None
    if (
        attempt.grade.passed
        and required_test is not None
        and required_test.knowledge_test_id == knowledge_test.id
    ):
        await Node.update(
            knowledge_test.root_node_id, {"required_test.passed_at": attempt.grade.graded_at}
        )
        await recompute_statuses([root.id])
    return attempt


def _with_grades(results: list[QuestionResult], grades: list[AnswerGrade]) -> list[QuestionResult]:
    grades_by_question_id = {grade.question_id: grade for grade in grades}
    return [
        result.model_copy(
            update={
                "score": grades_by_question_id[result.question_id].score,
                "feedback": grades_by_question_id[result.question_id].feedback,
            }
        )
        if result.question_id in grades_by_question_id
        else result
        for result in results
    ]


# All explain answers in one call; raises unless every one comes back graded.
async def _grade_with_llm(
    results: list[QuestionResult],
    questions_by_id: dict[ObjectId, Question],
    user_settings: UserSettings,
) -> list[AnswerGrade]:
    assert user_settings.llm_api_key is not None
    waiting = [result for result in results if result.score is None]
    answers_text = json.dumps(
        [
            {
                "question_id": str(result.question_id),
                "question": questions_by_id[result.question_id].prompt,
                "rubric": questions_by_id[result.question_id].rubric,
                "answer": result.answer,
            }
            for result in waiting
        ],
        indent=2,
    )
    graded = await complete_json(
        "grade_explain_answers",
        "grade_explain_answers_v1",
        answers_text,
        LlmGrades,
        user_settings.llm_api_key,
        user_settings.current_llm_model,
        user_settings.llm_monthly_cap_usd,
    )
    if {grade.question_id for grade in graded.grades} != {result.question_id for result in waiting}:
        raise ConflictError("Claude didn't grade every answer")
    return graded.grades


async def submit_attempt(knowledge_test_id: ObjectId, answers: dict[str, str]) -> AttemptDetail:
    knowledge_test = (await get_knowledge_test(knowledge_test_id)).knowledge_test
    question_ids = {str(question_id) for question_id in knowledge_test.question_ids}
    unknown = set(answers) - question_ids
    if unknown:
        raise InvalidError(
            f"Answers given for questions not in this test: {', '.join(sorted(unknown))}"
        )

    questions_by_id = {
        question.id: question
        for question in await Question.find({"_id": {"$in": knowledge_test.question_ids}})
    }
    results = []
    for question_id in knowledge_test.question_ids:
        answer = answers.get(str(question_id), "")
        results.append(
            QuestionResult(
                question_id=question_id,
                answer=answer,
                score=grade_in_code(questions_by_id[question_id], answer),
            )
        )
    attempt = Attempt(
        knowledge_test_id=knowledge_test.id, results=results, submitted_at=datetime.now(UTC)
    )
    await Attempt.insert(attempt)

    user_settings = await get_user_settings()
    if user_settings.llm_api_key is not None and any(
        result.score is None for result in results
    ):
        try:
            grades = await _grade_with_llm(results, questions_by_id, user_settings)
            attempt = attempt.model_copy(update={"results": _with_grades(results, grades)})
        except AppError as error:
            attempt = attempt.model_copy(update={"grading_error": str(error)})
    return await _attempt_detail(await _save_attempt(attempt, knowledge_test))


async def get_attempt(attempt_id: ObjectId) -> AttemptDetail:
    return await _attempt_detail(await _get_attempt(attempt_id))


async def list_ungraded_attempts() -> list[UngradedAttempt]:
    attempts = await Attempt.find({"grade": None}, sort=[("submitted_at", 1)])
    question_ids = [result.question_id for attempt in attempts for result in attempt.results]
    questions_by_id = {
        question.id: question for question in await Question.find({"_id": {"$in": question_ids}})
    }
    node_ids = list({question.node_id for question in questions_by_id.values()})
    slugs_by_node_id = {node.id: node.slug for node in await Node.find({"_id": {"$in": node_ids}})}
    ungraded = []
    for attempt in attempts:
        answers = []
        for result in attempt.results:
            if result.score is not None:
                continue
            question = questions_by_id[result.question_id]
            answers.append(
                UngradedAnswer(
                    question_id=question.id,
                    node_slug=slugs_by_node_id[question.node_id],
                    prompt=question.prompt,
                    rubric=question.rubric or "",
                    answer=result.answer,
                )
            )
        ungraded.append(UngradedAttempt(attempt_id=attempt.id, answers=answers))
    return ungraded


async def grade_answers(attempt_id: ObjectId, grades: list[AnswerGrade]) -> AttemptDetail:
    attempt = await _get_attempt(attempt_id)
    if attempt.grade is not None:
        raise ConflictError("This attempt is already graded")
    waiting_ids = {result.question_id for result in attempt.results if result.score is None}
    not_waiting = {grade.question_id for grade in grades} - waiting_ids
    if not_waiting:
        raise InvalidError(
            f"These questions aren't waiting for a grade: {', '.join(sorted(map(str, not_waiting)))}"
        )

    knowledge_test = (await get_knowledge_test(attempt.knowledge_test_id)).knowledge_test
    graded = await _save_attempt(
        attempt.model_copy(
            update={"results": _with_grades(attempt.results, grades), "grading_error": None}
        ),
        knowledge_test,
    )
    return await _attempt_detail(graded)
