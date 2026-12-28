from datetime import datetime, timedelta

from bson import ObjectId

from app.models.common import HourBucket
from app.models.node import Focus, Node
from app.models.work_session import WorkSession, WorkSessionOutcome

WINDOW = timedelta(days=30)
MIN_SESSIONS = 5

BucketKey = tuple[Focus, HourBucket]


# Whether each timed session in the window ended done, per node focus and hour bucket.
def bucket_outcomes(
    work_sessions: list[WorkSession], nodes_by_id: dict[ObjectId, Node], now: datetime
) -> dict[BucketKey, list[bool]]:
    outcomes_by_bucket: dict[BucketKey, list[bool]] = {}
    for work_session in work_sessions:
        node = nodes_by_id.get(work_session.node_id)
        if (
            node is None
            or work_session.hour_bucket is None
            or work_session.outcome is None
            or work_session.timer is None
            or now - work_session.timer.started_at > WINDOW
        ):
            continue
        key = (node.focus, work_session.hour_bucket)
        outcomes_by_bucket.setdefault(key, []).append(
            work_session.outcome == WorkSessionOutcome.DONE
        )
    return outcomes_by_bucket


# Done / started per bucket; buckets with too few sessions are left out.
def completion_rates(
    work_sessions: list[WorkSession], nodes_by_id: dict[ObjectId, Node], now: datetime
) -> dict[BucketKey, float]:
    return {
        key: sum(outcomes) / len(outcomes)
        for key, outcomes in bucket_outcomes(work_sessions, nodes_by_id, now).items()
        if len(outcomes) >= MIN_SESSIONS
    }


def best_hours_factor(
    rates: dict[BucketKey, float], focus: Focus, hour_bucket: HourBucket
) -> float:
    best_rate = max(rates.values(), default=0)
    if (focus, hour_bucket) not in rates or best_rate == 0:
        return 1.0
    return 0.8 + 0.4 * rates[(focus, hour_bucket)] / best_rate
