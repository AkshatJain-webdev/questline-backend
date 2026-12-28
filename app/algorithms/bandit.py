import random
from datetime import datetime, timedelta

from app.models.bandit_arm import BanditArm

WEEKLY_DECAY = 0.98
# Whether a chosen card counts as worked on depends on its work session ending this soon.
REWARD_WINDOW = timedelta(hours=24)


# Fades old evidence toward Beta(1, 1), so preferences can change; whole weeks only.
def with_decay(arm: BanditArm, now: datetime) -> BanditArm:
    weeks = (now - arm.decayed_at).days // 7
    if weeks == 0:
        return arm
    factor = WEEKLY_DECAY**weeks
    return arm.model_copy(
        update={
            "alpha": 1 + factor * (arm.alpha - 1),
            "beta": 1 + factor * (arm.beta - 1),
            "decayed_at": arm.decayed_at + timedelta(weeks=weeks),
        }
    )


def rewarded(arm: BanditArm, reward: int) -> BanditArm:
    return arm.model_copy(update={"alpha": arm.alpha + reward, "beta": arm.beta + 1 - reward})


def bandit_sample(arm: BanditArm, rng: random.Random) -> float:
    return rng.betavariate(arm.alpha, arm.beta)
