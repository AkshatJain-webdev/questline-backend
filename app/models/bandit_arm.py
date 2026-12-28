from datetime import datetime
from typing import ClassVar

from app.models.base import AppDBModel
from app.models.common import HourBucket, PyObjectId
from app.models.node import Focus


# Beta(alpha, beta) belief that a suggested node of this kind gets started and worked on.
class BanditArm(AppDBModel):
    COLLECTION: ClassVar[str] = "bandit_arms"

    goal_id: PyObjectId
    focus: Focus
    hour_bucket: HourBucket
    alpha: float = 1.0
    beta: float = 1.0
    # Weekly decay has been applied up to here.
    decayed_at: datetime
