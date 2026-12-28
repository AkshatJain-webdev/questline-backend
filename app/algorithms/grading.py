import string
from statistics import mean

from bson import ObjectId

from app.models.attempt import QuestionResult
from app.models.question import Question, QuestionType

WEAK_NODE_THRESHOLD = 0.7


def normalise_answer(text: str) -> str:
    without_punctuation = text.lower().translate(str.maketrans("", "", string.punctuation))
    return " ".join(without_punctuation.split())


# mcq and short answers have a known answer; explain answers need a grader and return None.
def grade_in_code(question: Question, answer: str) -> float | None:
    if not answer.strip():
        return 0.0
    match question.type:
        case QuestionType.MCQ:
            return 1.0 if answer.strip() == str(question.correct_choice) else 0.0
        case QuestionType.SHORT:
            accepted = {normalise_answer(accepted) for accepted in question.accepted_answers or []}
            return 1.0 if normalise_answer(answer) in accepted else 0.0
        case QuestionType.EXPLAIN:
            return None


def attempt_score(results: list[QuestionResult]) -> int:
    return round(mean(result.score or 0 for result in results) * 100)


# Nodes whose questions averaged below the threshold, worst first.
def weakest_node_ids(
    results: list[QuestionResult], node_id_by_question_id: dict[ObjectId, ObjectId]
) -> list[ObjectId]:
    scores_by_node_id: dict[ObjectId, list[float]] = {}
    for result in results:
        node_id = node_id_by_question_id[result.question_id]
        scores_by_node_id.setdefault(node_id, []).append(result.score or 0)
    averages = {node_id: mean(scores) for node_id, scores in scores_by_node_id.items()}
    weak = [node_id for node_id, average in averages.items() if average < WEAK_NODE_THRESHOLD]
    return sorted(weak, key=lambda node_id: averages[node_id])
