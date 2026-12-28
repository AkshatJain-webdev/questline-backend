import random
from datetime import UTC, datetime

from bson import ObjectId
from pydantic import BaseModel

from app.algorithms.bandit import bandit_sample, with_decay
from app.algorithms.best_hours import WINDOW, best_hours_factor, completion_rates
from app.algorithms.calibration import calibrated_minutes, calibration_multiplier
from app.algorithms.hour_buckets import hour_bucket
from app.algorithms.interview_matching import interview_boosts
from app.algorithms.picker import (
    card_reasons,
    choose_cards,
    is_candidate,
    neglect_multiplier,
    picker_score,
)
from app.algorithms.unlock import remaining_gaps_if_done, unlock_value
from app.models.common import PyObjectId
from app.models.goal import Goal
from app.models.interview import Interview
from app.models.node import Focus, Node, NodeStatus
from app.models.prerequisite import Prerequisite
from app.models.suggestion import Suggestion
from app.models.work_session import WorkSession
from app.services.bandit import get_arm, record_best_pick_skipped
from app.services.errors import NotFoundError
from app.services.interviews import local_today
from app.services.work_sessions import get_goal_activity


# The numbers behind a card's score, so the app can explain why it ranks where it does.
class ScoreBreakdown(BaseModel):
    score: float
    # Draw from the bandit arm for this goal, focus and time of day; 0.5 is neutral.
    bandit_sample: float
    # 0.8 to 1.2: how often nodes of this focus get finished at this time of day; 1.0 is neutral.
    best_hours_factor: float
    # 0 to 1: how much an upcoming interview needs this node; 0 without one.
    interview_boost: float
    goal_days_idle: int
    goal_minutes_last_week: int
    nodes_brought_closer: int


class PickerCard(BaseModel):
    node: Node
    goal: Goal
    # The estimate scaled by how long the user usually takes on this kind of node.
    calibrated_minutes: int
    reasons: list[str]
    score_breakdown: ScoreBreakdown


class ChosenSuggestions(BaseModel):
    candidate_count: int
    cards: list[PickerCard]


class PickerResult(BaseModel):
    suggestion_id: PyObjectId
    # How many nodes fit the focus and minutes, before cards were chosen.
    candidate_count: int
    items: list[PickerCard]


# Ranks without logging a Suggestion; minutes_available None means any length fits.
async def choose_suggestions(
    focus: Focus,
    minutes_available: int | None,
    avoid_goal_ids: list[ObjectId],
    utc_offset_minutes: int,
    rng: random.Random,
    now: datetime,
) -> ChosenSuggestions:
    goals_by_id = {goal.id: goal for goal in await Goal.find()}
    nodes = await Node.find()
    finished_nodes = [node for node in nodes if node.status == NodeStatus.DONE]
    open_nodes = [node for node in nodes if node.status == NodeStatus.OPEN]
    calibrated_minutes_by_node_id = {
        node.id: calibrated_minutes(
            node, calibration_multiplier(node.goal_id, node.focus, finished_nodes)
        )
        for node in open_nodes
    }
    candidates = [
        node
        for node in open_nodes
        if is_candidate(
            node,
            goals_by_id[node.goal_id],
            calibrated_minutes_by_node_id[node.id],
            focus,
            minutes_available,
            avoid_goal_ids,
        )
    ]

    # Any work session counts as started, even a timer that's still running.
    worked_goal_ids = set(await WorkSession.distinct("goal_id"))
    activity_by_goal_id = await get_goal_activity(list(goals_by_id), now)
    neglect_by_goal_id = {
        goal.id: neglect_multiplier(
            goal,
            activity_by_goal_id[goal.id].days_idle,
            activity_by_goal_id[goal.id].minutes_last_week,
        )
        for goal in goals_by_id.values()
    }

    # Worked out on every call; there are too few nodes to be worth caching.
    gaps_by_candidate_id = remaining_gaps_if_done(candidates, nodes, await Prerequisite.find())
    current_hour_bucket = hour_bucket(now, utc_offset_minutes)
    recent_timed_sessions = await WorkSession.find(
        {"timer.started_at": {"$gte": now - WINDOW}, "hour_bucket": {"$ne": None}}
    )
    rates = completion_rates(recent_timed_sessions, {node.id: node for node in nodes}, now)
    best_hours_by_node_id = {
        node.id: best_hours_factor(rates, node.focus, current_hour_bucket) for node in candidates
    }
    boosts_by_node_id = interview_boosts(await Interview.find(), local_today(utc_offset_minutes))
    boost_by_node_id = {
        node.id: boosts_by_node_id[node.id][0] if node.id in boosts_by_node_id else 0.0
        for node in candidates
    }
    company_by_node_id = {
        node_id: interview.company for node_id, (_, interview) in boosts_by_node_id.items()
    }
    sample_by_node_id = {}
    for node in candidates:
        arm = with_decay(await get_arm(node.goal_id, node.focus, current_hour_bucket), now)
        sample_by_node_id[node.id] = bandit_sample(arm, rng)
    score_by_node_id = {
        node.id: picker_score(
            sample_by_node_id[node.id],
            neglect_by_goal_id[node.goal_id],
            boost_by_node_id[node.id],
            unlock_value(gaps_by_candidate_id[node.id]),
            best_hours_by_node_id[node.id],
        )
        for node in candidates
    }

    # Highest score first; slug breaks ties so the same data always gives the same order.
    ranked_candidates = sorted(candidates, key=lambda node: (-score_by_node_id[node.id], node.slug))
    cards = choose_cards(ranked_candidates, calibrated_minutes_by_node_id)

    picker_cards = [
        PickerCard(
            node=card,
            goal=goals_by_id[card.goal_id],
            calibrated_minutes=calibrated_minutes_by_node_id[card.id],
            reasons=card_reasons(
                card.goal_id in worked_goal_ids,
                activity_by_goal_id[card.goal_id].days_idle,
                len(gaps_by_candidate_id[card.id]),
                company_by_node_id.get(card.id),
            ),
            score_breakdown=ScoreBreakdown(
                score=score_by_node_id[card.id],
                bandit_sample=sample_by_node_id[card.id],
                best_hours_factor=best_hours_by_node_id[card.id],
                interview_boost=boost_by_node_id[card.id],
                goal_days_idle=activity_by_goal_id[card.goal_id].days_idle,
                goal_minutes_last_week=activity_by_goal_id[card.goal_id].minutes_last_week,
                nodes_brought_closer=len(gaps_by_candidate_id[card.id]),
            ),
        )
        for card in cards
    ]
    return ChosenSuggestions(candidate_count=len(candidates), cards=picker_cards)


async def pick(
    focus: Focus,
    minutes_available: int,
    avoid_goal_ids: list[ObjectId],
    utc_offset_minutes: int,
    rng: random.Random,
    skipped_suggestion_id: ObjectId | None = None,
) -> PickerResult:
    if skipped_suggestion_id is not None:
        skipped_suggestion = await Suggestion.get(skipped_suggestion_id)
        if skipped_suggestion is None:
            raise NotFoundError(f"Suggestion {skipped_suggestion_id} not found")
        await record_best_pick_skipped(skipped_suggestion)
    now = datetime.now(UTC)
    chosen = await choose_suggestions(
        focus, minutes_available, avoid_goal_ids, utc_offset_minutes, rng, now
    )
    suggestion = await Suggestion.insert(
        Suggestion(
            created_at=now,
            hour_bucket=hour_bucket(now, utc_offset_minutes),
            focus=focus,
            minutes_available=minutes_available,
            avoid_goal_ids=avoid_goal_ids,
            candidate_node_ids=[card.node.id for card in chosen.cards],
        )
    )
    return PickerResult(
        suggestion_id=suggestion.id, candidate_count=chosen.candidate_count, items=chosen.cards
    )
