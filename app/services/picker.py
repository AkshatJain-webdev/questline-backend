from datetime import UTC, datetime, timedelta

from bson import ObjectId
from pydantic import BaseModel

from app.algorithms.picker import (
    NEGLECT_WINDOW_DAYS,
    card_reasons,
    choose_cards,
    days_idle,
    is_candidate,
    minutes_logged,
    neglect_multiplier,
    picker_score,
)
from app.algorithms.unlock import remaining_gaps_if_done, unlock_value
from app.models.common import PyObjectId
from app.models.goal import Goal
from app.models.node import Focus, Node, NodeStatus
from app.models.prerequisite import Prerequisite
from app.models.suggestion import Suggestion
from app.models.work_session import WorkSession


# The numbers behind a card's score, so the app can explain why it ranks where it does.
class ScoreBreakdown(BaseModel):
    score: float
    goal_days_idle: int
    goal_minutes_last_week: int
    nodes_brought_closer: int


class PickerCard(BaseModel):
    node: Node
    goal: Goal
    reasons: list[str]
    score_breakdown: ScoreBreakdown


class PickerResult(BaseModel):
    suggestion_id: PyObjectId
    # How many nodes fit the focus and minutes, before cards were chosen.
    candidate_count: int
    items: list[PickerCard]


async def pick(
    focus: Focus, minutes_available: int, avoid_goal_ids: list[ObjectId]
) -> PickerResult:
    now = datetime.now(UTC)
    goals_by_id = {goal.id: goal for goal in await Goal.find()}
    nodes = await Node.find()
    candidates = [
        node
        for node in nodes
        if node.status == NodeStatus.OPEN
        and is_candidate(node, goals_by_id[node.goal_id], focus, minutes_available, avoid_goal_ids)
    ]

    week_start = now - timedelta(days=NEGLECT_WINDOW_DAYS)
    last_week_work_sessions = await WorkSession.find({"logged_at": {"$gte": week_start}})
    # Any work session counts as started, even a timer that's still running.
    worked_goal_ids = set(await WorkSession.distinct("goal_id"))
    neglect_by_goal_id: dict[ObjectId, float] = {}
    days_idle_by_goal_id: dict[ObjectId, int] = {}
    minutes_last_week_by_goal_id: dict[ObjectId, int] = {}
    for goal in goals_by_id.values():
        goal_work_sessions = [
            work_session
            for work_session in last_week_work_sessions
            if work_session.goal_id == goal.id
        ]
        days_idle_by_goal_id[goal.id] = days_idle(goal_work_sessions, now)
        minutes_last_week_by_goal_id[goal.id] = minutes_logged(goal_work_sessions)
        neglect_by_goal_id[goal.id] = neglect_multiplier(
            goal, days_idle_by_goal_id[goal.id], minutes_last_week_by_goal_id[goal.id]
        )

    # Worked out on every call; there are too few nodes to be worth caching.
    gaps_by_candidate_id = remaining_gaps_if_done(candidates, nodes, await Prerequisite.find())
    score_by_node_id = {
        node.id: picker_score(
            neglect_by_goal_id[node.goal_id], unlock_value(gaps_by_candidate_id[node.id])
        )
        for node in candidates
    }

    # Highest score first; slug breaks ties so the same data always gives the same order.
    ranked_candidates = sorted(candidates, key=lambda node: (-score_by_node_id[node.id], node.slug))
    cards = choose_cards(ranked_candidates)

    suggestion = await Suggestion.insert(
        Suggestion(
            created_at=now,
            focus=focus,
            minutes_available=minutes_available,
            avoid_goal_ids=avoid_goal_ids,
            candidate_node_ids=[card.id for card in cards],
        )
    )
    items = [
        PickerCard(
            node=card,
            goal=goals_by_id[card.goal_id],
            reasons=card_reasons(
                card.goal_id in worked_goal_ids,
                days_idle_by_goal_id[card.goal_id],
                len(gaps_by_candidate_id[card.id]),
            ),
            score_breakdown=ScoreBreakdown(
                score=score_by_node_id[card.id],
                goal_days_idle=days_idle_by_goal_id[card.goal_id],
                goal_minutes_last_week=minutes_last_week_by_goal_id[card.goal_id],
                nodes_brought_closer=len(gaps_by_candidate_id[card.id]),
            ),
        )
        for card in cards
    ]
    return PickerResult(suggestion_id=suggestion.id, candidate_count=len(candidates), items=items)
