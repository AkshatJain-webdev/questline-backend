import random
from datetime import UTC, date, datetime

from pydantic import BaseModel

from app.algorithms.interview_matching import is_upcoming
from app.algorithms.picker import NEGLECTED_REASON_MIN_DAYS, neglect_multiplier
from app.models.goal import Goal
from app.models.node import Focus, NodeStatus
from app.services.forecast import get_forecasts
from app.services.goals import GoalOverview, get_overview
from app.services.interviews import get_interview_detail, list_interviews, local_today
from app.services.picker import PickerCard, choose_suggestions
from app.services.reviews import list_due_reviews
from app.services.stats import get_consistency

MAX_NEGLECTED_GOALS = 3
MAX_INTERVIEW_NODES = 3
# Below this chance of being ready by the target date, the goal is worth a warning.
ALERT_PROBABILITY = 0.5
# Time assumed for each energy level's suggestion.
MINUTES_BY_FOCUS = {Focus.LOW: 30, Focus.MEDIUM: 60, Focus.DEEP: 90}


class BriefNode(BaseModel):
    slug: str
    title: str
    goal: str
    focus: Focus
    # The estimate scaled by the user's usual pace.
    calibrated_minutes: int
    reasons: list[str]


class NeglectedGoal(BaseModel):
    goal: str
    # Stops counting at 7.
    days_idle: int
    # Minutes short of the goal's weekly minimum over the last 7 days.
    week_deficit_min: int
    next_node: BriefNode | None


class NextInterview(BaseModel):
    company: str
    date: date
    # Titles of the unfinished nodes that matter most for it.
    top_nodes: list[str]


class ForecastAlert(BaseModel):
    goal: str
    target_date: date
    p_ready_by_target: float


class DailyBrief(BaseModel):
    date: date
    consistency_7d: str
    # Most neglected first.
    neglected_goals: list[NeglectedGoal]
    reviews_due: int
    next_interview: NextInterview | None
    # One per energy level; empty when nothing open fits.
    suggestions: dict[Focus, BriefNode | None]
    forecast_alerts: list[ForecastAlert]


def _brief_node(card: PickerCard) -> BriefNode:
    return BriefNode(
        slug=card.node.slug,
        title=card.node.title,
        goal=card.goal.title,
        focus=card.node.focus,
        calibrated_minutes=card.calibrated_minutes,
        reasons=card.reasons,
    )


def _neglect(overview: GoalOverview) -> float:
    return neglect_multiplier(overview.goal, overview.days_idle, overview.minutes_last_week)


# The best of the goal's open nodes, whatever energy and time it takes.
async def _next_node(
    goal: Goal, all_goals: list[Goal], utc_offset_minutes: int, rng: random.Random
) -> BriefNode | None:
    other_goal_ids = [other.id for other in all_goals if other.id != goal.id]
    suggestions = await choose_suggestions(
        Focus.DEEP, None, other_goal_ids, utc_offset_minutes, rng, datetime.now(UTC)
    )
    return _brief_node(suggestions.cards[0]) if suggestions.cards else None


async def _neglected_goals(
    overviews: list[GoalOverview], utc_offset_minutes: int, rng: random.Random
) -> list[NeglectedGoal]:
    # A goal with nothing open can't be acted on, so it isn't worth a line.
    neglected = [
        overview
        for overview in overviews
        if not overview.goal.archived
        and overview.open_nodes > 0
        and overview.days_idle >= NEGLECTED_REASON_MIN_DAYS
    ]
    all_goals = [overview.goal for overview in overviews]
    return [
        NeglectedGoal(
            goal=overview.goal.title,
            days_idle=overview.days_idle,
            week_deficit_min=max(0, overview.goal.weekly_min_minutes - overview.minutes_last_week),
            next_node=await _next_node(overview.goal, all_goals, utc_offset_minutes, rng),
        )
        for overview in sorted(neglected, key=_neglect, reverse=True)[:MAX_NEGLECTED_GOALS]
    ]


async def _next_interview(utc_offset_minutes: int, today: date) -> NextInterview | None:
    interviews = await list_interviews(utc_offset_minutes)
    if not interviews or not is_upcoming(interviews[0], today):
        return None
    detail = await get_interview_detail(interviews[0].id)
    unfinished_titles = [
        matched.node.title
        for matched in detail.matched_nodes
        if matched.node.status not in (NodeStatus.DONE, NodeStatus.ARCHIVED)
    ]
    return NextInterview(
        company=detail.interview.company,
        date=detail.interview.round_date,
        top_nodes=unfinished_titles[:MAX_INTERVIEW_NODES],
    )


# A node that suits two energy levels is only suggested for the lower one.
async def _suggestions(
    utc_offset_minutes: int, rng: random.Random
) -> dict[Focus, BriefNode | None]:
    suggestions: dict[Focus, BriefNode | None] = {}
    suggested_slugs: set[str] = set()
    for focus, minutes_available in MINUTES_BY_FOCUS.items():
        chosen = await choose_suggestions(
            focus, minutes_available, [], utc_offset_minutes, rng, datetime.now(UTC)
        )
        new_cards = [card for card in chosen.cards if card.node.slug not in suggested_slugs]
        suggestions[focus] = _brief_node(new_cards[0]) if new_cards else None
        if new_cards:
            suggested_slugs.add(new_cards[0].node.slug)
    return suggestions


async def _forecast_alerts(
    overviews: list[GoalOverview], utc_offset_minutes: int
) -> list[ForecastAlert]:
    titles_by_goal_id = {overview.goal.id: overview.goal.title for overview in overviews}
    return [
        ForecastAlert(
            goal=titles_by_goal_id[forecast.goal_id],
            target_date=forecast.target_date,
            p_ready_by_target=round(forecast.probability_by_target, 2),
        )
        for forecast in await get_forecasts(utc_offset_minutes)
        if forecast.target_date is not None
        and forecast.probability_by_target is not None
        and forecast.probability_by_target < ALERT_PROBABILITY
    ]


async def get_daily_brief(utc_offset_minutes: int) -> DailyBrief:
    today = local_today(utc_offset_minutes)
    # Seeded by the date, so asking again the same day suggests the same nodes.
    rng = random.Random(today.isoformat())
    overviews = await get_overview()
    consistency = await get_consistency(utc_offset_minutes)
    return DailyBrief(
        date=today,
        consistency_7d=f"{sum(day.worked for day in consistency.days)}/{len(consistency.days)}",
        neglected_goals=await _neglected_goals(overviews, utc_offset_minutes, rng),
        reviews_due=len(await list_due_reviews()),
        next_interview=await _next_interview(utc_offset_minutes, today),
        suggestions=await _suggestions(utc_offset_minutes, rng),
        forecast_alerts=await _forecast_alerts(overviews, utc_offset_minutes),
    )
