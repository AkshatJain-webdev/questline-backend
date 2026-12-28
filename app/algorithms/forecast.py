import random
from bisect import bisect_left
from datetime import datetime, timedelta
from functools import cache
from itertools import accumulate
from math import ceil

from bson import ObjectId

from app.algorithms.unlock import is_rollup, required_score
from app.models.node import Node, NodeStatus
from app.models.prerequisite import Prerequisite
from app.models.work_session import WorkSession

# An unfinished node has at least this much left, however long it has already taken.
MIN_REMAINING_MINUTES = 15
HISTORY_DAYS = 21
# With less history than this, the goal's pace is a guess around PRIOR_DAILY_MINUTES.
MIN_HISTORY_DAYS = 7
PRIOR_DAILY_MINUTES = 45
SIMULATIONS = 2000
# A simulation that hasn't finished by then counts as never finishing.
HORIZON_DAYS = 730


# The goal's closing nodes: top level, and only done once their test is passed.
def unfinished_boss_nodes(goal_nodes: list[Node]) -> list[Node]:
    return [
        node
        for node in goal_nodes
        if node.parent_id is None
        and node.required_test is not None
        and node.status not in (NodeStatus.DONE, NodeStatus.ARCHIVED)
    ]


def remaining_minutes(node: Node, calibrated_minutes: int) -> int:
    return max(
        calibrated_minutes - node.consumed_minutes,
        min(calibrated_minutes, MIN_REMAINING_MINUTES),
    )


# Minutes to finish all these nodes by the cheapest route, or None if one can never open.
def minutes_to_finish(
    target_nodes: list[Node],
    nodes: list[Node],
    prerequisites: list[Prerequisite],
    calibrated_minutes_by_node_id: dict[ObjectId, int],
) -> int | None:
    nodes_by_id = {node.id: node for node in nodes}
    prerequisite_nodes_by_node_id: dict[ObjectId, list[Node]] = {node.id: [] for node in nodes}
    for prerequisite in prerequisites:
        prerequisite_nodes_by_node_id[prerequisite.node_id].append(
            nodes_by_id[prerequisite.prerequisite_node_id]
        )

    def total_minutes(node_ids: frozenset[ObjectId]) -> int:
        return sum(
            remaining_minutes(nodes_by_id[node_id], calibrated_minutes_by_node_id[node_id])
            for node_id in node_ids
            if not is_rollup(nodes_by_id[node_id], prerequisite_nodes_by_node_id[node_id])
        )

    # Every unfinished node on the way to finishing this one, itself included.
    @cache
    def needed_node_ids(node_id: ObjectId) -> frozenset[ObjectId] | None:
        node = nodes_by_id[node_id]
        if node.status != NodeStatus.LOCKED:
            return frozenset([node_id])

        prerequisite_nodes = prerequisite_nodes_by_node_id[node_id]
        unfinished = [each for each in prerequisite_nodes if each.status != NodeStatus.DONE]
        done_score = sum(
            each.score for each in prerequisite_nodes if each.status == NodeStatus.DONE
        )
        missing_score = max(0, required_score(node, prerequisite_nodes) - done_score)

        # The cheapest nodes found so far for each score they add up to.
        cheapest_by_score: dict[int, frozenset[ObjectId]] = {0: frozenset()}
        for prerequisite_node in unfinished:
            prerequisite_needs = needed_node_ids(prerequisite_node.id)
            if prerequisite_needs is None:
                continue
            for score, node_ids in list(cheapest_by_score.items()):
                new_score = min(score + prerequisite_node.score, missing_score)
                new_node_ids = node_ids | prerequisite_needs
                current = cheapest_by_score.get(new_score)
                if current is None or total_minutes(new_node_ids) < total_minutes(current):
                    cheapest_by_score[new_score] = new_node_ids

        if missing_score not in cheapest_by_score:
            return None
        return cheapest_by_score[missing_score] | {node_id}

    all_needed: frozenset[ObjectId] = frozenset()
    for target_node in target_nodes:
        target_needs = needed_node_ids(target_node.id)
        if target_needs is None:
            return None
        all_needed |= target_needs
    return total_minutes(all_needed)


# Minutes on each complete local day since the goal's first work session, for up to 21 days.
def daily_minutes_history(
    goal_work_sessions: list[WorkSession], now: datetime, utc_offset_minutes: int
) -> list[int]:
    offset = timedelta(minutes=utc_offset_minutes)
    today = (now + offset).date()
    minutes_by_day = {today - timedelta(days=back): 0 for back in range(1, HISTORY_DAYS + 1)}
    first_day = today
    for work_session in goal_work_sessions:
        if work_session.logged_at is None:
            continue
        day = (work_session.logged_at + offset).date()
        first_day = min(first_day, day)
        if day in minutes_by_day:
            minutes_by_day[day] += work_session.minutes or 0
    return [minutes for day, minutes in minutes_by_day.items() if day >= first_day]


# Days until the work is done in each simulation, fewest first; HORIZON_DAYS + 1 means never.
def simulate_days_to_finish(
    minutes_left: int, daily_history: list[int], rng: random.Random
) -> list[int]:
    if minutes_left == 0:
        return [0] * SIMULATIONS
    results = []
    for _ in range(SIMULATIONS):
        if len(daily_history) >= MIN_HISTORY_DAYS:
            daily_minutes: list[float] = rng.choices(daily_history, k=HORIZON_DAYS)
        else:
            daily_minutes = [rng.expovariate(1 / PRIOR_DAILY_MINUTES) for _ in range(HORIZON_DAYS)]
        minutes_done_by_day = list(accumulate(daily_minutes))
        # The first day with enough minutes done; day 1 is tomorrow.
        results.append(bisect_left(minutes_done_by_day, minutes_left) + 1)
    return sorted(results)


# Days by which this share of the simulations has finished; None if they don't within the horizon.
def days_at_share(days_to_finish: list[int], share: float) -> int | None:
    days = days_to_finish[ceil(share * len(days_to_finish)) - 1]
    return days if days <= HORIZON_DAYS else None


def probability_within(days_to_finish: list[int], days: int) -> float:
    return sum(each <= min(days, HORIZON_DAYS) for each in days_to_finish) / len(days_to_finish)
