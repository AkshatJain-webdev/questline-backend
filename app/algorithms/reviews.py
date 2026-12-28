from datetime import datetime

from bson import ObjectId
from fsrs import Card, Rating, Scheduler, State

from app.models.review_state import ReviewState

# A node is a big unit, so the minute-long learning steps are off; no fuzzing keeps it reproducible.
SCHEDULER = Scheduler(learning_steps=(), relearning_steps=(), enable_fuzzing=False)


def rating_for_score(score: float) -> Rating:
    if score < 50:
        return Rating.Again
    if score < 70:
        return Rating.Hard
    if score < 90:
        return Rating.Good
    return Rating.Easy


def _card(review_state: ReviewState) -> Card:
    return Card(
        state=State(review_state.state),
        step=review_state.step,
        stability=review_state.stability,
        difficulty=review_state.difficulty,
        due=review_state.due_at,
        last_review=review_state.last_review_at,
    )


def reviewed(review_state: ReviewState, rating: Rating, now: datetime) -> ReviewState:
    card, _ = SCHEDULER.review_card(_card(review_state), rating, now)
    return review_state.model_copy(
        update={
            "state": card.state.value,
            "step": card.step,
            "stability": card.stability,
            "difficulty": card.difficulty,
            "due_at": card.due,
            "last_review_at": card.last_review,
        }
    )


# Finishing a node counts as its first review, rated Good.
def first_review_state(node_id: ObjectId, now: datetime) -> ReviewState:
    unreviewed = ReviewState(
        node_id=node_id,
        state=State.Learning.value,
        step=0,
        stability=None,
        difficulty=None,
        due_at=now,
        last_review_at=None,
    )
    return reviewed(unreviewed, Rating.Good, now)


# Chance the node is still remembered now, 0 to 1.
def retrievability(review_state: ReviewState, now: datetime) -> float:
    return SCHEDULER.get_card_retrievability(_card(review_state), now)
