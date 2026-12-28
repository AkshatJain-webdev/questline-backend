from datetime import datetime
from typing import ClassVar

from app.models.base import AppDBModel
from app.models.common import PyObjectId


# A finished node's FSRS card: when it's next due for review and how well it's remembered.
class ReviewState(AppDBModel):
    COLLECTION: ClassVar[str] = "review_states"

    node_id: PyObjectId
    # FSRS State: 1 learning, 2 review, 3 relearning.
    state: int
    step: int | None
    stability: float | None
    difficulty: float | None
    due_at: datetime
    last_review_at: datetime | None
