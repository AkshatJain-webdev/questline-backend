import math
from collections import Counter
from datetime import datetime

from bson import ObjectId

from app.models.goal import Goal
from app.models.node import Focus, Node
from app.models.work_session import WorkSession

FOCUS_LEVELS = [Focus.LOW, Focus.MEDIUM, Focus.DEEP]
# A node may run a little over the time available.
MINUTES_SLACK = 1.25
# Idle days stop adding neglect after a week, so only the last week of work sessions is needed.
NEGLECT_WINDOW_DAYS = 7
CARD_COUNT = 5
MAX_CARDS_PER_GOAL = 2
QUICK_OPTION_MAX_MINUTES = 15
NEGLECTED_REASON_MIN_DAYS = 3


def is_candidate(
    node: Node,
    goal: Goal,
    calibrated_minutes: int,
    focus: Focus,
    minutes_available: int | None,
    avoid_goal_ids: list[ObjectId],
) -> bool:
    return (
        FOCUS_LEVELS.index(node.focus) <= FOCUS_LEVELS.index(focus)
        and (minutes_available is None or calibrated_minutes <= minutes_available * MINUTES_SLACK)
        and goal.id not in avoid_goal_ids
        and not goal.archived
    )


def days_idle(goal_last_week_work_sessions: list[WorkSession], now: datetime) -> int:
    logged_times = [
        work_session.logged_at
        for work_session in goal_last_week_work_sessions
        if work_session.logged_at is not None
    ]
    if not logged_times:
        return NEGLECT_WINDOW_DAYS
    return min((now - max(logged_times)).days, NEGLECT_WINDOW_DAYS)


def minutes_logged(work_sessions: list[WorkSession]) -> int:
    return sum(work_session.minutes or 0 for work_session in work_sessions)


def neglect_multiplier(goal: Goal, goal_days_idle: int, goal_minutes_last_week: int) -> float:
    week_deficit = 0.0
    if goal.weekly_min_minutes > 0:
        missing_minutes = max(0, goal.weekly_min_minutes - goal_minutes_last_week)
        week_deficit = missing_minutes / goal.weekly_min_minutes
    return 1 + 0.12 * goal_days_idle + 0.5 * week_deficit


# Review urgency is left out at its neutral value.
def picker_score(
    bandit_sample: float,
    neglect: float,
    interview_boost: float,
    unlock_value: float,
    best_hours_factor: float,
) -> float:
    return (
        bandit_sample
        * neglect
        * (1 + interview_boost)
        * (1 + 0.15 * math.log1p(unlock_value))
        * best_hours_factor
    )


def is_quick_option(node: Node, calibrated_minutes: int) -> bool:
    return node.focus == Focus.LOW and calibrated_minutes <= QUICK_OPTION_MAX_MINUTES


def choose_cards(
    ranked_candidates: list[Node], calibrated_minutes_by_node_id: dict[ObjectId, int]
) -> list[Node]:
    cards: list[Node] = []
    cards_per_goal: Counter[ObjectId] = Counter()
    for node in ranked_candidates:
        if len(cards) == CARD_COUNT:
            break
        if cards_per_goal[node.goal_id] == MAX_CARDS_PER_GOAL:
            continue
        cards.append(node)
        cards_per_goal[node.goal_id] += 1

    # There should always be something small to do, even on a bad day.
    if any(is_quick_option(card, calibrated_minutes_by_node_id[card.id]) for card in cards):
        return cards
    quick_option = next(
        (
            node
            for node in ranked_candidates
            if is_quick_option(node, calibrated_minutes_by_node_id[node.id])
        ),
        None,
    )
    if quick_option is None:
        return cards
    if len(cards) == CARD_COUNT:
        cards[-1] = quick_option
    else:
        cards.append(quick_option)
    return cards


def card_reasons(
    goal_has_work_sessions: bool,
    goal_days_idle: int,
    nodes_brought_closer: int,
    boosted_for_company: str | None,
) -> list[str]:
    reasons = []
    if boosted_for_company is not None:
        reasons.append(f"boosted for {boosted_for_company}")
    if not goal_has_work_sessions:
        reasons.append("not started yet")
    elif goal_days_idle >= NEGLECTED_REASON_MIN_DAYS:
        reasons.append(f"neglected {goal_days_idle} days")
    if nodes_brought_closer > 0:
        reasons.append(f"unlocks {nodes_brought_closer}")
    return reasons
