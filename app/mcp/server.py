import functools
import random
from collections.abc import Awaitable, Callable
from datetime import date
from typing import Annotated

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field

from app.models.changeset import ChangesetSource, ChangesetStatus, Operation
from app.models.common import PyObjectId
from app.models.goal import Goal
from app.models.interview import MatchSource
from app.models.node import Focus, Node, NodeStatus
from app.models.prerequisite import Prerequisite
from app.models.question import QuestionAuthor, QuestionContent
from app.services import (
    changesets,
    daily_brief,
    goals,
    interviews,
    knowledge_tests,
    nodes,
    picker,
    prerequisites,
)
from app.services.daily_brief import DailyBrief
from app.services.errors import AppError
from app.services.goals import GoalOverview
from app.services.interviews import AssistantMatch, InterviewDetail
from app.services.knowledge_tests import AnswerGrade, UngradedAttempt

INSTRUCTIONS = """Questline is the user's personal goal tracker. Each goal is a roadmap of nodes.

- A node is one piece of work. Its done_criteria names an output ("fixed three borrow checker \
errors without cloning"), never an input ("read chapter 4"). est_minutes is the time to finish it \
and focus (low, medium or deep) the energy it needs. Split anything that can't be finished and \
judged in one sitting into smaller nodes.
- parent_id only nests nodes for display. Unlocking comes from prerequisites: a node opens once \
the scores of its done prerequisites add up to required_open_score, or once all of them are done \
when that is null.
- A child that isn't optional is automatically a prerequisite of its parent, so the parent \
completes when its required children are done. optional marks bonus work the parent doesn't wait \
for.
- Statuses (locked, open, in_progress, done, archived) are set by the server.
- Slugs are unique across all goals: lowercase words joined by hyphens, e.g. "rust-ownership-01".
- Reading is direct, but every change to goals and nodes goes through propose_changes. It creates \
a pending changeset that the user reviews and accepts in the app; nothing changes until then.
- Interviews push the nodes they need up the user's suggestions as the date nears. The app only \
matches a job description by tags and titles, so after add_interview, or when list_interviews \
shows matched_by "heuristic", read get_interview and match by meaning with \
set_interview_matches."""

questline_mcp = MCPServer("Questline", instructions=INSTRUCTIONS)


# Registers a tool whose service errors reach the agent with their message, not a generic one.
def tool[**P, R](function: Callable[P, Awaitable[R]]) -> Callable[P, Awaitable[R]]:
    @functools.wraps(function)
    async def run(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return await function(*args, **kwargs)
        except AppError as error:
            raise ToolError(str(error)) from None

    questline_mcp.tool()(run)
    return run


# A node without its long text and server-set fields, to keep tool output short.
class NodeSummary(BaseModel):
    id: PyObjectId
    slug: str
    goal_id: PyObjectId
    parent_id: PyObjectId | None
    title: str
    status: NodeStatus
    focus: Focus
    est_minutes: int
    optional: bool
    score: int
    required_open_score: int | None
    done_criteria: str
    abandon_count: int


def summarize(node: Node) -> NodeSummary:
    return NodeSummary.model_validate(node.model_dump())


class GoalTreeSummary(BaseModel):
    goal: Goal
    nodes: list[NodeSummary]
    prerequisites: list[Prerequisite]


class NodeDetail(BaseModel):
    node: Node
    prerequisite_nodes: list[NodeSummary]


class SuggestionCard(BaseModel):
    node: NodeSummary
    goal_title: str
    # est_minutes scaled by how long the user usually takes on this kind of node.
    calibrated_minutes: int
    reasons: list[str]


class SuggestNextResult(BaseModel):
    suggestion_id: PyObjectId
    # Nodes that fit the focus and minutes, before the cards were chosen.
    candidate_count: int
    cards: list[SuggestionCard]


class AddQuestionsResult(BaseModel):
    node_slug: str
    added: int


class GradeAnswersResult(BaseModel):
    attempt_id: PyObjectId
    # Set once every answer in the attempt has a grade.
    score: int | None
    passed: bool | None


class MatchedNodeSummary(BaseModel):
    slug: str
    title: str
    goal_title: str
    match: float
    reason: str


class InterviewSummary(BaseModel):
    interview_id: PyObjectId
    company: str
    round_date: date
    # heuristic means nobody has matched it by meaning yet.
    matched_by: MatchSource
    matches: list[MatchedNodeSummary]


def summarize_interview(detail: InterviewDetail) -> InterviewSummary:
    return InterviewSummary(
        interview_id=detail.interview.id,
        company=detail.interview.company,
        round_date=detail.interview.round_date,
        matched_by=detail.interview.matched_by,
        matches=[
            MatchedNodeSummary(
                slug=matched.node.slug,
                title=matched.node.title,
                goal_title=matched.goal.title,
                match=matched.match,
                reason=matched.reason,
            )
            for matched in detail.matched_nodes
        ],
    )


# Enough about a node to judge whether an interview needs it.
class CandidateNode(BaseModel):
    slug: str
    title: str
    done_criteria: str
    tags: list[str]


class InterviewWithCandidates(BaseModel):
    interview: InterviewSummary
    jd_text: str
    candidate_nodes: list[CandidateNode]


class ProposeChangesResult(BaseModel):
    changeset_id: PyObjectId
    status: ChangesetStatus
    ops: list[str]


@tool
async def get_overview() -> list[GoalOverview]:
    """Every goal with its recent activity and node counts.

    days_idle is days since work was last logged on the goal, capped at 7.
    minutes_last_week is compared against the goal's weekly_min_minutes.
    """
    return await goals.get_overview()


@tool
async def get_daily_brief(utc_offset_minutes: int = 0) -> DailyBrief:
    """What matters today, for a short morning message.

    neglected_goals have had no work for 3 days or more, most neglected first; days_idle stops
    counting at 7, and next_node is the best thing to do on that goal. suggestions has one node per
    energy level, for about 30 (low), 60 (medium) and 90 (deep) minutes. forecast_alerts are goals
    less than 50% likely to be ready by their target date or interview. utc_offset_minutes is how
    far the user's clock is ahead of UTC (330 in India); it decides which day today is.
    """
    return await daily_brief.get_daily_brief(utc_offset_minutes)


@tool
async def list_open_nodes(
    goal_id: PyObjectId | None = None,
    focus: Focus | None = None,
    max_minutes: int | None = None,
) -> list[NodeSummary]:
    """Nodes that can be worked on now.

    focus keeps nodes needing that much focus or less (low < medium < deep).
    max_minutes keeps nodes estimated at that many minutes or fewer.
    """
    return [summarize(node) for node in await nodes.list_open_nodes(goal_id, focus, max_minutes)]


@tool
async def get_goal_tree(goal_id: PyObjectId) -> GoalTreeSummary:
    """Every node in a goal and the prerequisite links touching them.

    Use it to find node ids before proposing changes to an existing goal.
    """
    tree = await goals.get_goal_tree(goal_id)
    return GoalTreeSummary(
        goal=tree.goal,
        nodes=[summarize(node) for node in tree.nodes],
        prerequisites=tree.prerequisites,
    )


@tool
async def get_node(node_id: PyObjectId | None = None, slug: str | None = None) -> NodeDetail:
    """One node in full, found by id or slug, with the nodes it needs."""
    if node_id is not None:
        node = await nodes.get_node(node_id)
    elif slug is not None:
        node = await nodes.get_node_by_slug(slug)
    else:
        raise ToolError("Give node_id or slug")
    prerequisite_nodes = await prerequisites.list_prerequisite_nodes(node.id)
    return NodeDetail(
        node=node, prerequisite_nodes=[summarize(node) for node in prerequisite_nodes]
    )


@tool
async def suggest_next(
    focus: Focus,
    minutes_available: int,
    avoid_goal_ids: list[PyObjectId] | None = None,
    utc_offset_minutes: int = 0,
) -> SuggestNextResult:
    """Up to five open nodes to work on now, best first, as on the app's Today screen.

    focus is the energy the user has (low, medium or deep); nodes needing more are left out.
    Nodes whose calibrated minutes (the estimate scaled by the user's usual pace) are up to 1.25
    times minutes_available are included. Goals that have been
    neglected, and nodes that unlock others, rank higher. To skip a goal, call again with its id
    added to avoid_goal_ids. utc_offset_minutes is how far the user's clock is ahead of UTC
    (330 in India); it tells which part of their day it is.
    """
    result = await picker.pick(
        focus, minutes_available, avoid_goal_ids or [], utc_offset_minutes, random.Random()
    )
    return SuggestNextResult(
        suggestion_id=result.suggestion_id,
        candidate_count=result.candidate_count,
        cards=[
            SuggestionCard(
                node=summarize(card.node),
                goal_title=card.goal.title,
                calibrated_minutes=card.calibrated_minutes,
                reasons=card.reasons,
            )
            for card in result.items
        ],
    )


@tool
async def propose_changes(
    summary: str, ops: Annotated[list[Operation], Field(min_length=1)]
) -> ProposeChangesResult:
    """Propose roadmap changes as one changeset that the user reviews in the app.

    summary is one line saying what the changeset does. ops run in order and are accepted all
    together or not at all:
    - create_goal: key, title, description, color (hex), weekly_min_minutes, target_date
      (YYYY-MM-DD or null)
    - create_node: key, goal, parent (or null), slug, title, description, done_criteria, optional,
      score, est_minutes, focus, tags, required_open_score, resources (name to URL)
    - update_node: node, changes (any of parent_id, title, description, done_criteria, optional,
      score, required_open_score, est_minutes, focus, tags, resources)
    - add_prerequisite / remove_prerequisite: node, prerequisite_node (prerequisite_node must be
      done before node can open)
    - archive_node: node; takes it off the roadmap and keeps its history. Archive its children
      first.

    A goal or node created here has a key starting with $ ("$goal", "$n1"), which later ops use
    where an existing id would go. update_node, remove_prerequisite and archive_node take existing
    ids only; find them with get_goal_tree.

    Example, a goal with a parent node, two required steps under it, and a project that needs the
    parent:
    [
      {"op": "create_goal", "key": "$goal", "title": "Learn Rust",
       "description": "Build small command-line tools in Rust.", "color": "#ea580c",
       "weekly_min_minutes": 180, "target_date": null},
      {"op": "create_node", "key": "$basics", "goal": "$goal", "parent": null,
       "slug": "rust-basics", "title": "Basics", "description": "Core ideas.",
       "done_criteria": "All required children are done.", "est_minutes": 0, "focus": "medium"},
      {"op": "create_node", "key": "$ownership", "goal": "$goal", "parent": "$basics",
       "slug": "rust-ownership-01", "title": "Ownership and moves",
       "description": "The ownership chapter of the Rust book and its exercises.",
       "done_criteria": "Can explain why a moved value can't be used again, with an example.",
       "score": 2, "est_minutes": 90, "focus": "deep", "tags": ["rust"],
       "resources": {"book": "https://doc.rust-lang.org/book/ch04-00-understanding-ownership.html"}
      },
      {"op": "create_node", "key": "$borrowing", "goal": "$goal", "parent": "$basics",
       "slug": "rust-borrowing-01", "title": "Borrowing and lifetimes",
       "description": "References and the borrow checker's rules.",
       "done_criteria": "Fixed three borrow checker errors without cloning.",
       "score": 2, "est_minutes": 120, "focus": "deep"},
      {"op": "create_node", "key": "$cli", "goal": "$goal", "parent": null,
       "slug": "rust-cli-tool-01", "title": "Build a CLI tool",
       "description": "A small grep clone.",
       "done_criteria": "Runs on a real file and handles a missing file without panicking.",
       "score": 3, "est_minutes": 180, "focus": "deep"},
      {"op": "add_prerequisite", "node": "$cli", "prerequisite_node": "$basics"}
    ]
    """
    changeset = await changesets.create_changeset(ChangesetSource.MCP, summary, ops)
    return ProposeChangesResult(
        changeset_id=changeset.id,
        status=changeset.status,
        ops=[op.label() for op in changeset.ops],
    )


@tool
async def add_questions(
    questions: Annotated[list[QuestionContent], Field(min_length=1)],
    node_id: PyObjectId | None = None,
    slug: str | None = None,
) -> AddQuestionsResult:
    """Add questions to a node's question bank, found by id or slug, so the user can take tests.

    Read the node with get_node first and test its done_criteria and description. Write 8 to 12
    questions: about half mcq, 30% short, 20% explain, with difficulty 1 (recall) to 3 (applying
    it to a new case). Each type needs its own answer fields:
    - mcq: 4 choices and correct_choice, the index of the right one.
    - short: accepted_answers, each a word, number or short phrase. Answers are graded by exact
      match after lowercasing and removing punctuation, so list every reasonable spelling.
    - explain: a rubric naming the points a full answer covers.
    A test on a parent node draws on its leaf nodes, so add questions to the leaves.
    """
    if node_id is not None:
        node = await nodes.get_node(node_id)
    elif slug is not None:
        node = await nodes.get_node_by_slug(slug)
    else:
        raise ToolError("Give node_id or slug")
    added = await knowledge_tests.add_questions(node.id, questions, QuestionAuthor.AGENT)
    return AddQuestionsResult(node_slug=node.slug, added=len(added))


@tool
async def list_ungraded_answers() -> list[UngradedAttempt]:
    """Explain answers from the user's tests that are waiting for a grade, oldest attempt first.

    Grade each against its rubric with grade_answers.
    """
    return await knowledge_tests.list_ungraded_attempts()


@tool
async def grade_answers(attempt_id: PyObjectId, grades: list[AnswerGrade]) -> GradeAnswersResult:
    """Grade explain answers from list_ungraded_answers.

    score runs from 0 to 1: the share of the rubric's points the answer covers correctly. feedback
    is one or two sentences for the user, naming what was missing or wrong. The attempt's score is
    worked out once all its answers have a grade.
    """
    detail = await knowledge_tests.grade_answers(attempt_id, grades)
    grade = detail.attempt.grade
    return GradeAnswersResult(
        attempt_id=detail.attempt.id,
        score=grade.score if grade else None,
        passed=grade.passed if grade else None,
    )


@tool
async def list_nodes_to_split() -> list[NodeSummary]:
    """Nodes the user has abandoned twice or more, most abandoned first.

    A node that keeps being abandoned is usually too big to finish in one sitting. To split one,
    read it with get_node, then propose_changes with 2 to 4 create_node ops whose parent is its id,
    each finishable in one sitting with an output-based done_criteria. Children that aren't
    optional become its prerequisites, so it completes when they're done.
    """
    return [summarize(node) for node in await nodes.list_nodes_to_split()]


@tool
async def add_interview(company: str, round_date: date, jd_text: str) -> InterviewSummary:
    """Add an interview the user has coming up, with its full job description.

    The app matches nodes by tags and titles right away. Follow up with get_interview and
    set_interview_matches to match by meaning.
    """
    interview = await interviews.create_interview(company, round_date, jd_text)
    return summarize_interview(await interviews.get_interview_detail(interview.id))


@tool
async def list_interviews(utc_offset_minutes: int = 0) -> list[InterviewSummary]:
    """The user's interviews, upcoming ones first and soonest at the top, then past ones.

    matched_by is "heuristic" until an assistant matches the interview by meaning.
    """
    return [
        summarize_interview(await interviews.get_interview_detail(interview.id))
        for interview in await interviews.list_interviews(utc_offset_minutes)
    ]


@tool
async def get_interview(interview_id: PyObjectId) -> InterviewWithCandidates:
    """One interview's job description, its current matches and every node it could match.

    Judge which candidate_nodes prepare the user for this role, then call set_interview_matches.
    """
    detail = await interviews.get_interview_detail(interview_id)
    return InterviewWithCandidates(
        interview=summarize_interview(detail),
        jd_text=detail.interview.jd_text,
        candidate_nodes=[
            CandidateNode.model_validate(node.model_dump())
            for node in await interviews.list_matchable_nodes()
        ],
    )


@tool
async def set_interview_matches(
    interview_id: PyObjectId, matches: list[AssistantMatch]
) -> InterviewSummary:
    """Replace an interview's matched nodes with your own, chosen from get_interview.

    match runs from 0 to 1: 1 for a skill the role is built around, about 0.5 for one it mentions.
    Leave out nodes it doesn't need; 5 to 20 is usual. reason is a few words for the user, such as
    "They run high-traffic services". If the role needs something no node covers, offer to add it
    with propose_changes, then match it once the user has accepted.
    """
    await interviews.set_assistant_matches(interview_id, matches)
    return summarize_interview(await interviews.get_interview_detail(interview_id))


@tool
async def update_interview(
    interview_id: PyObjectId,
    company: str | None = None,
    round_date: date | None = None,
    jd_text: str | None = None,
) -> InterviewSummary:
    """Change an interview's company, date or job description; leave out what stays the same.

    A new job description is matched by tags and titles again, so match it by meaning afterwards.
    """
    given = {"company": company, "round_date": round_date, "jd_text": jd_text}
    changes = {field: value for field, value in given.items() if value is not None}
    await interviews.update_interview(interview_id, changes)
    return summarize_interview(await interviews.get_interview_detail(interview_id))
