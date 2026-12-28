from datetime import UTC, date, datetime, timedelta
from typing import Any

from bson import ObjectId
from pydantic import BaseModel, Field, ValidationError

from app.algorithms.interview_matching import (
    heuristic_matches,
    is_upcoming,
    matchable_nodes,
)
from app.models.goal import Goal
from app.models.interview import Interview, InterviewMatch, MatchSource
from app.models.node import Node, NodeStatus
from app.services.errors import InvalidError, NotFoundError


def local_today(utc_offset_minutes: int) -> date:
    return (datetime.now(UTC) + timedelta(minutes=utc_offset_minutes)).date()


class MatchedNode(BaseModel):
    node: Node
    goal: Goal
    match: float
    reason: str


class InterviewDetail(BaseModel):
    interview: Interview
    # Leaves out nodes deleted since they were matched.
    matched_nodes: list[MatchedNode]


# Nodes of goals still being worked on.
async def list_active_goal_nodes() -> list[Node]:
    archived_goal_ids = await Goal.distinct("_id", {"archived": True})
    return await Node.find({"goal_id": {"$nin": archived_goal_ids}})


# Upcoming first, soonest at the top; then past ones, latest first.
async def list_interviews(utc_offset_minutes: int) -> list[Interview]:
    today = local_today(utc_offset_minutes)
    interviews = await Interview.find(sort=[("round_date", 1)])
    upcoming = [interview for interview in interviews if is_upcoming(interview, today)]
    past = [interview for interview in interviews if not is_upcoming(interview, today)]
    return [*upcoming, *reversed(past)]


async def get_interview(interview_id: ObjectId) -> Interview:
    interview = await Interview.get(interview_id)
    if interview is None:
        raise NotFoundError(f"Interview {interview_id} not found")
    return interview


async def get_interview_detail(interview_id: ObjectId) -> InterviewDetail:
    interview = await get_interview(interview_id)
    node_ids = [match.node_id for match in interview.matches]
    nodes_by_id = {node.id: node for node in await Node.find({"_id": {"$in": node_ids}})}
    goals_by_id = {goal.id: goal for goal in await Goal.find()}
    return InterviewDetail(
        interview=interview,
        matched_nodes=[
            MatchedNode(
                node=nodes_by_id[match.node_id],
                goal=goals_by_id[nodes_by_id[match.node_id].goal_id],
                match=match.match,
                reason=match.reason,
            )
            for match in interview.matches
            if match.node_id in nodes_by_id
        ],
    )


async def create_interview(company: str, round_date: date, jd_text: str) -> Interview:
    return await Interview.insert(
        Interview(
            company=company,
            round_date=round_date,
            jd_text=jd_text,
            matches=heuristic_matches(jd_text, await list_active_goal_nodes()),
            created_at=datetime.now(UTC),
        )
    )


async def update_interview(interview_id: ObjectId, changes: dict[str, Any]) -> Interview:
    current = await get_interview(interview_id)
    try:
        updated = Interview.model_validate(current.model_dump() | changes)
    except ValidationError as error:
        raise InvalidError.from_validation_error(error) from None
    # The old matches, even the assistant's, were for a different job description.
    if updated.jd_text != current.jd_text:
        updated.matches = heuristic_matches(updated.jd_text, await list_active_goal_nodes())
        updated.matched_by = MatchSource.HEURISTIC
    await Interview.replace(updated)
    return updated


class AssistantMatch(BaseModel):
    node_slug: str
    match: float = Field(ge=0, le=1)
    reason: str = Field(min_length=1)


# Unfinished nodes an interview could be matched to.
async def list_matchable_nodes() -> list[Node]:
    return matchable_nodes(await list_active_goal_nodes())


# The assistant's matches replace whatever was there.
async def set_assistant_matches(
    interview_id: ObjectId, assistant_matches: list[AssistantMatch]
) -> Interview:
    interview = await get_interview(interview_id)
    slugs = [match.node_slug for match in assistant_matches]
    if len(set(slugs)) != len(slugs):
        raise InvalidError("Each node can only be matched once")
    nodes = await Node.find({"slug": {"$in": slugs}, "status": {"$ne": NodeStatus.ARCHIVED}})
    node_ids_by_slug = {node.slug: node.id for node in nodes}
    unknown = [slug for slug in slugs if slug not in node_ids_by_slug]
    if unknown:
        raise InvalidError(f"No active node has these slugs: {', '.join(unknown)}")

    interview.matches = [
        InterviewMatch(
            node_id=node_ids_by_slug[match.node_slug], match=match.match, reason=match.reason
        )
        for match in sorted(assistant_matches, key=lambda match: -match.match)
    ]
    interview.matched_by = MatchSource.ASSISTANT
    await Interview.replace(interview)
    return interview


async def delete_interview(interview_id: ObjectId) -> None:
    if not await Interview.delete(interview_id):
        raise NotFoundError(f"Interview {interview_id} not found")
