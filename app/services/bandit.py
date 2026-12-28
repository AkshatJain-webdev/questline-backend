from datetime import UTC, datetime

from bson import ObjectId

from app.algorithms.bandit import REWARD_WINDOW, rewarded, with_decay
from app.models.bandit_arm import BanditArm
from app.models.common import HourBucket
from app.models.node import Focus, Node
from app.models.suggestion import Suggestion
from app.models.work_session import WorkSession, WorkSessionOutcome


# An arm that has never been rewarded isn't stored; it starts at Beta(1, 1).
async def get_arm(goal_id: ObjectId, focus: Focus, hour_bucket: HourBucket) -> BanditArm:
    key = {"goal_id": goal_id, "focus": focus, "hour_bucket": hour_bucket}
    stored = await BanditArm.find_one(key)
    return stored or BanditArm(**key, decayed_at=datetime.now(UTC))


async def _record_reward(
    goal_id: ObjectId, focus: Focus, hour_bucket: HourBucket, reward: int
) -> None:
    arm = rewarded(
        with_decay(await get_arm(goal_id, focus, hour_bucket), datetime.now(UTC)), reward
    )
    if await BanditArm.get(arm.id) is None:
        await BanditArm.insert(arm)
    else:
        await BanditArm.replace(arm)


# The best pick was passed over: another card was started, or Skip goal was pressed on it.
async def record_best_pick_skipped(suggestion: Suggestion) -> None:
    if suggestion.hour_bucket is None:
        return
    best_pick = await Node.get(suggestion.candidate_node_ids[0])
    if best_pick is not None:
        await _record_reward(best_pick.goal_id, best_pick.focus, suggestion.hour_bucket, 0)


# A chosen card counts as worked on if its session ended done or partial within the window.
async def record_chosen_card(work_session: WorkSession, node: Node) -> None:
    if work_session.suggestion_id is None or work_session.logged_at is None:
        return
    suggestion = await Suggestion.get(work_session.suggestion_id)
    if suggestion is None or suggestion.hour_bucket is None:
        return
    worked_on = work_session.outcome in (WorkSessionOutcome.DONE, WorkSessionOutcome.PARTIAL)
    in_time = work_session.logged_at - suggestion.created_at <= REWARD_WINDOW
    await _record_reward(
        node.goal_id, node.focus, suggestion.hour_bucket, int(worked_on and in_time)
    )
