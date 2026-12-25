import functools
from collections.abc import Awaitable, Callable

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel

from app.models.common import PyObjectId
from app.models.goal import Goal
from app.models.node import Focus, Node, NodeStatus
from app.models.prerequisite import Prerequisite
from app.services import goals, nodes, prerequisites
from app.services.errors import AppError
from app.services.goals import GoalOverview

questline_mcp = MCPServer("Questline")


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


def summarize(node: Node) -> NodeSummary:
    return NodeSummary.model_validate(node.model_dump())


class GoalTreeSummary(BaseModel):
    goal: Goal
    nodes: list[NodeSummary]
    prerequisites: list[Prerequisite]


class NodeDetail(BaseModel):
    node: Node
    prerequisite_nodes: list[NodeSummary]


@tool
async def get_overview() -> list[GoalOverview]:
    """Every goal with its recent activity and node counts.

    days_idle is days since work was last logged on the goal, capped at 7.
    minutes_last_week is compared against the goal's weekly_min_minutes.
    """
    return await goals.get_overview()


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
