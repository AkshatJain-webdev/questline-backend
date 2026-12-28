from datetime import UTC, date, datetime, timedelta

from pydantic import BaseModel

from app.algorithms.best_hours import (
    MIN_SESSIONS,
    WINDOW,
    best_hours_factor,
    bucket_outcomes,
    completion_rates,
)
from app.algorithms.calibration import bucket_multiplier, is_calibration_sample
from app.algorithms.consistency import DAYS, worked_days
from app.models.common import HourBucket
from app.models.goal import Goal
from app.models.node import Focus, Node, NodeStatus, TimeDriftReason
from app.models.work_session import WorkSession
from app.services.nodes import list_nodes_to_split
from app.services.readiness import GoalReadiness, get_readiness_by_goal_id


class ConsistencyDay(BaseModel):
    date: date
    worked: bool


class Consistency(BaseModel):
    # Oldest first, ending today.
    days: list[ConsistencyDay]
    # Days worked out of the last 7, 0 to 1.
    score: float


async def get_consistency(utc_offset_minutes: int) -> Consistency:
    now = datetime.now(UTC)
    # A day of slack covers the offset, which can put "7 days ago" up to 14 hours further back.
    recent = await WorkSession.find({"logged_at": {"$gte": now - timedelta(days=DAYS + 1)}})
    days = [
        ConsistencyDay(date=day, worked=worked)
        for day, worked in worked_days(recent, now, utc_offset_minutes)
    ]
    return Consistency(days=days, score=sum(day.worked for day in days) / DAYS)


class GoalStats(BaseModel):
    goal: Goal
    readiness: GoalReadiness | None
    # How long the user takes against estimates on this goal; empty with too little history.
    calibration_multiplier: float | None


class CalibrationBucket(BaseModel):
    goal_title: str
    focus: Focus
    multiplier: float
    finished_nodes: int


class EstimateAccuracy(BaseModel):
    finished_nodes: int
    # Finished nodes where the user said the estimate itself was off.
    estimate_off: int


class BestHoursCell(BaseModel):
    focus: Focus
    hour_bucket: HourBucket
    sessions: int
    # Empty below the minimum number of sessions.
    completion_rate: float | None
    factor: float


class StatsOverview(BaseModel):
    consistency: Consistency
    goals: list[GoalStats]
    calibration: list[CalibrationBucket]
    estimate_accuracy: EstimateAccuracy
    best_hours: list[BestHoursCell]
    # Sessions needed in a cell before it counts.
    best_hours_min_sessions: int
    nodes_to_split: list[Node]


async def get_stats_overview(utc_offset_minutes: int) -> StatsOverview:
    now = datetime.now(UTC)
    goals = await Goal.find({"archived": False})
    nodes = await Node.find()
    finished = [node for node in nodes if node.status == NodeStatus.DONE]
    samples = [node for node in finished if is_calibration_sample(node)]
    readiness_by_goal_id = await get_readiness_by_goal_id()

    goal_stats = []
    calibration = []
    for goal in goals:
        goal_samples = [node for node in samples if node.goal_id == goal.id]
        goal_stats.append(
            GoalStats(
                goal=goal,
                readiness=readiness_by_goal_id.get(goal.id),
                calibration_multiplier=bucket_multiplier(goal_samples),
            )
        )
        for focus in Focus:
            bucket_samples = [node for node in goal_samples if node.focus == focus]
            multiplier = bucket_multiplier(bucket_samples)
            if multiplier is not None:
                calibration.append(
                    CalibrationBucket(
                        goal_title=goal.title,
                        focus=focus,
                        multiplier=multiplier,
                        finished_nodes=len(bucket_samples),
                    )
                )

    timed_sessions = await WorkSession.find(
        {"timer.started_at": {"$gte": now - WINDOW}, "hour_bucket": {"$ne": None}}
    )
    nodes_by_id = {node.id: node for node in nodes}
    outcomes = bucket_outcomes(timed_sessions, nodes_by_id, now)
    rates = completion_rates(timed_sessions, nodes_by_id, now)
    best_hours = [
        BestHoursCell(
            focus=focus,
            hour_bucket=bucket,
            sessions=len(outcomes.get((focus, bucket), [])),
            completion_rate=rates.get((focus, bucket)),
            factor=best_hours_factor(rates, focus, bucket),
        )
        for focus in Focus
        for bucket in HourBucket
    ]

    return StatsOverview(
        consistency=await get_consistency(utc_offset_minutes),
        goals=goal_stats,
        calibration=calibration,
        estimate_accuracy=EstimateAccuracy(
            finished_nodes=sum(node.est_minutes > 0 for node in finished),
            estimate_off=sum(
                node.time_drift_reason == TimeDriftReason.ESTIMATE_OFF for node in finished
            ),
        ),
        best_hours=best_hours,
        best_hours_min_sessions=MIN_SESSIONS,
        nodes_to_split=await list_nodes_to_split(),
    )
