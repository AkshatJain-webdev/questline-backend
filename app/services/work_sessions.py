from datetime import UTC, datetime, timedelta

from bson import ObjectId
from pydantic import BaseModel

from app.algorithms.hour_buckets import hour_bucket
from app.algorithms.lifecycle import needs_test_pass
from app.algorithms.picker import NEGLECT_WINDOW_DAYS, days_idle, minutes_logged
from app.models.node import Focus, Node, NodeStatus, TimeDriftReason
from app.models.prerequisite import Prerequisite
from app.models.suggestion import Suggestion
from app.models.work_session import WorkSession, WorkSessionOutcome, WorkSessionTimer
from app.services.bandit import record_best_pick_skipped, record_chosen_card
from app.services.errors import ConflictError, InvalidError, NotFoundError
from app.services.lifecycle import recompute_statuses
from app.services.nodes import get_node
from app.services.reviews import create_review_state


class ActiveWorkSession(BaseModel):
    work_session: WorkSession
    node: Node


class GoalActivity(BaseModel):
    days_idle: int
    minutes_last_week: int


# Only the last week matters: idle days stop counting after NEGLECT_WINDOW_DAYS.
async def get_goal_activity(
    goal_ids: list[ObjectId], now: datetime
) -> dict[ObjectId, GoalActivity]:
    week_start = now - timedelta(days=NEGLECT_WINDOW_DAYS)
    last_week_work_sessions = await WorkSession.find({"logged_at": {"$gte": week_start}})
    activity_by_goal_id: dict[ObjectId, GoalActivity] = {}
    for goal_id in goal_ids:
        goal_work_sessions = [
            work_session
            for work_session in last_week_work_sessions
            if work_session.goal_id == goal_id
        ]
        activity_by_goal_id[goal_id] = GoalActivity(
            days_idle=days_idle(goal_work_sessions, now),
            minutes_last_week=minutes_logged(goal_work_sessions),
        )
    return activity_by_goal_id


async def _get_open_node(node_id: ObjectId) -> Node:
    node = await get_node(node_id)
    if node.status != NodeStatus.OPEN:
        raise ConflictError(f"Only an open node can be worked on; this one is {node.status}")
    return node


def _check_test_passed(node: Node, outcome: WorkSessionOutcome) -> None:
    if outcome == WorkSessionOutcome.DONE and needs_test_pass(node):
        raise ConflictError("Pass this node's test before marking it done")


def _check_time_drift_reason(
    outcome: WorkSessionOutcome, time_drift_reason: TimeDriftReason | None
) -> None:
    if time_drift_reason is not None and outcome != WorkSessionOutcome.DONE:
        raise InvalidError("A time drift reason can only be given when the node is done")


async def _finish_node(
    node: Node,
    minutes: int,
    outcome: WorkSessionOutcome,
    time_drift_reason: TimeDriftReason | None,
) -> None:
    consumed_minutes = node.consumed_minutes + minutes
    if outcome == WorkSessionOutcome.DONE:
        finished = node.model_copy(
            update={
                "status": NodeStatus.DONE,
                "completed_at": datetime.now(UTC),
                "consumed_minutes": consumed_minutes,
                "time_drift_reason": time_drift_reason,
            }
        )
        await Node.replace(finished)
        await create_review_state(node.id)
        await recompute_statuses(await Prerequisite.list_dependent_ids([node.id]))
        return

    abandon_count = node.abandon_count + (1 if outcome == WorkSessionOutcome.ABANDONED else 0)
    reopened = node.model_copy(
        update={
            "status": NodeStatus.OPEN,
            "consumed_minutes": consumed_minutes,
            "abandon_count": abandon_count,
        }
    )
    await Node.replace(reopened)
    # Its prerequisites may have been edited mid-session, so it might be locked now.
    await recompute_statuses([node.id])


async def start_work_session(
    node_id: ObjectId,
    focus_at_start: Focus,
    suggestion_id: ObjectId | None,
    utc_offset_minutes: int,
) -> WorkSession:
    node = await _get_open_node(node_id)
    if await WorkSession.get_active() is not None:
        raise ConflictError("A timer is already running; end it first")
    if suggestion_id is not None:
        suggestion = await Suggestion.get(suggestion_id)
        if suggestion is None:
            raise NotFoundError(f"Suggestion {suggestion_id} not found")
        await Suggestion.update(suggestion_id, {"chosen_node_id": node.id})
        if suggestion.candidate_node_ids[0] != node.id:
            await record_best_pick_skipped(suggestion)

    started_at = datetime.now(UTC)
    work_session = WorkSession(
        node_id=node.id,
        goal_id=node.goal_id,
        focus_at_start=focus_at_start,
        suggestion_id=suggestion_id,
        timer=WorkSessionTimer(started_at=started_at),
        hour_bucket=hour_bucket(started_at, utc_offset_minutes),
    )
    await Node.replace(node.model_copy(update={"status": NodeStatus.IN_PROGRESS}))
    return await WorkSession.insert(work_session)


async def end_work_session(
    work_session_id: ObjectId,
    outcome: WorkSessionOutcome,
    minutes: int | None,
    note: str,
    time_drift_reason: TimeDriftReason | None,
) -> WorkSession:
    work_session = await WorkSession.get(work_session_id)
    if work_session is None:
        raise NotFoundError(f"Work session {work_session_id} not found")
    if work_session.logged_at is not None:
        raise ConflictError("This work session has already ended")
    node = await get_node(work_session.node_id)
    _check_test_passed(node, outcome)
    _check_time_drift_reason(outcome, time_drift_reason)

    # Only a running timer can be ended, and it always has one.
    assert work_session.timer is not None
    ended_at = datetime.now(UTC)
    if minutes is None:
        minutes = int((ended_at - work_session.timer.started_at).total_seconds() // 60)

    ended = work_session.model_copy(
        update={
            "minutes": minutes,
            "logged_at": ended_at,
            "outcome": outcome,
            "note": note,
            "timer": work_session.timer.model_copy(update={"ended_at": ended_at}),
        }
    )
    await WorkSession.replace(ended)
    await record_chosen_card(ended, node)
    await _finish_node(node, minutes, outcome, time_drift_reason)
    return ended


async def log_work_session(
    node_id: ObjectId,
    minutes: int,
    outcome: WorkSessionOutcome,
    note: str,
    time_drift_reason: TimeDriftReason | None,
) -> WorkSession:
    node = await _get_open_node(node_id)
    _check_test_passed(node, outcome)
    _check_time_drift_reason(outcome, time_drift_reason)

    work_session = WorkSession(
        node_id=node.id,
        goal_id=node.goal_id,
        minutes=minutes,
        logged_at=datetime.now(UTC),
        outcome=outcome,
        note=note,
    )
    await WorkSession.insert(work_session)
    await _finish_node(node, minutes, outcome, time_drift_reason)
    return work_session


async def get_active_work_session() -> ActiveWorkSession | None:
    work_session = await WorkSession.get_active()
    if work_session is None:
        return None
    return ActiveWorkSession(work_session=work_session, node=await get_node(work_session.node_id))
