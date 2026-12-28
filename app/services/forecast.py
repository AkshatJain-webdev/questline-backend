import random
from datetime import UTC, date, datetime, timedelta

from pydantic import BaseModel

from app.algorithms.calibration import calibrated_minutes, calibration_multiplier
from app.algorithms.forecast import (
    MIN_HISTORY_DAYS,
    daily_minutes_history,
    days_at_share,
    minutes_to_finish,
    probability_within,
    simulate_days_to_finish,
    unfinished_boss_nodes,
)
from app.algorithms.interview_matching import next_interview_for
from app.models.common import PyObjectId
from app.models.goal import Goal
from app.models.interview import Interview
from app.models.node import Node, NodeStatus
from app.models.prerequisite import Prerequisite
from app.models.work_session import WorkSession


class GoalForecast(BaseModel):
    goal_id: PyObjectId
    remaining_minutes: int
    # Dates by which half and 80% of the simulations finish; empty when more than two years away.
    median_date: date | None
    date_80_percent: date | None
    # The goal's own target, or else the next interview that needs one of its nodes.
    target_date: date | None
    # Set when target_date is an interview.
    interview_company: str | None
    # Share of simulations that finish by the target date; empty without one.
    probability_by_target: float | None
    # False while there's under a week of history, so the pace is assumed.
    uses_own_pace: bool


# One per goal that still has a boss node to finish.
async def get_forecasts(utc_offset_minutes: int) -> list[GoalForecast]:
    now = datetime.now(UTC)
    today = (now + timedelta(minutes=utc_offset_minutes)).date()
    goals = await Goal.find({"archived": False})
    nodes = await Node.find()
    prerequisites = await Prerequisite.find()
    work_sessions = await WorkSession.find({"logged_at": {"$ne": None}})
    interviews = await Interview.find()
    finished_nodes = [node for node in nodes if node.status == NodeStatus.DONE]

    # Prerequisites can cross goals, so any unfinished node may be on the way.
    calibrated_minutes_by_node_id = {
        node.id: calibrated_minutes(
            node, calibration_multiplier(node.goal_id, node.focus, finished_nodes)
        )
        for node in nodes
        if node.status != NodeStatus.DONE
    }

    forecasts = []
    for goal in goals:
        goal_nodes = [node for node in nodes if node.goal_id == goal.id]
        boss_nodes = unfinished_boss_nodes(goal_nodes)
        if not boss_nodes:
            continue
        remaining = minutes_to_finish(
            boss_nodes, nodes, prerequisites, calibrated_minutes_by_node_id
        )
        if remaining is None:
            continue

        daily_history = daily_minutes_history(
            [work_session for work_session in work_sessions if work_session.goal_id == goal.id],
            now,
            utc_offset_minutes,
        )
        interview = None
        if goal.target_date is None:
            interview = next_interview_for(goal_nodes, interviews, today)
        target_date = interview.round_date if interview else goal.target_date
        # Seeded by the goal, so the dates don't move each time the page loads.
        rng = random.Random(str(goal.id))
        days_to_finish = simulate_days_to_finish(remaining, daily_history, rng)
        median_days = days_at_share(days_to_finish, 0.5)
        days_80_percent = days_at_share(days_to_finish, 0.8)
        forecasts.append(
            GoalForecast(
                goal_id=goal.id,
                remaining_minutes=remaining,
                median_date=None if median_days is None else today + timedelta(days=median_days),
                date_80_percent=(
                    None if days_80_percent is None else today + timedelta(days=days_80_percent)
                ),
                target_date=target_date,
                interview_company=interview.company if interview else None,
                probability_by_target=(
                    None
                    if target_date is None
                    else probability_within(days_to_finish, (target_date - today).days)
                ),
                uses_own_pace=len(daily_history) >= MIN_HISTORY_DAYS,
            )
        )
    return forecasts
