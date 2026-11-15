from datetime import UTC, datetime, timedelta

from bson import ObjectId
from pydantic import BaseModel

from app.algorithms.picker import (
    NEGLECT_WINDOW_DAYS,
    card_reasons,
    choose_cards,
    days_idle,
    is_candidate,
    neglect_multiplier,
    picker_score,
)
from app.models.common import PyObjectId
from app.models.goal import Goal
from app.models.node import Focus, Node, NodeStatus
from app.models.suggestion import Suggestion
from app.models.work_session import WorkSession


class PickerCard(BaseModel):
    node: Node
    goal: Goal
    reasons: list[str]


class PickerResult(BaseModel):
    suggestion_id: PyObjectId
    items: list[PickerCard]


async def pick(
    focus: Focus, minutes_available: int, avoid_goal_ids: list[ObjectId]
) -> PickerResult:
    now = datetime.now(UTC)
    goals_by_id = {goal.id: goal for goal in await Goal.find()}
    candidates = [
        node
        for node in await Node.find({"status": NodeStatus.OPEN})
        if is_candidate(node, goals_by_id[node.goal_id], focus, minutes_available, avoid_goal_ids)
    ]

    week_start = now - timedelta(days=NEGLECT_WINDOW_DAYS)
    last_week_work_sessions = await WorkSession.find({"logged_at": {"$gte": week_start}})
    # Any work session counts as started, even a timer that's still running.
    worked_goal_ids = set(await WorkSession.distinct("goal_id"))
    score_by_goal_id: dict[ObjectId, float] = {}
    reasons_by_goal_id: dict[ObjectId, list[str]] = {}
    for goal in goals_by_id.values():
        goal_work_sessions = [
            work_session
            for work_session in last_week_work_sessions
            if work_session.goal_id == goal.id
        ]
        score_by_goal_id[goal.id] = picker_score(neglect_multiplier(goal, goal_work_sessions, now))
        reasons_by_goal_id[goal.id] = card_reasons(
            goal.id in worked_goal_ids, days_idle(goal_work_sessions, now)
        )

    # Highest score first; slug breaks ties so the same data always gives the same order.
    ranked_candidates = sorted(
        candidates, key=lambda node: (-score_by_goal_id[node.goal_id], node.slug)
    )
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
            node=card, goal=goals_by_id[card.goal_id], reasons=reasons_by_goal_id[card.goal_id]
        )
        for card in cards
    ]
    return PickerResult(suggestion_id=suggestion.id, items=items)
