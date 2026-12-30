from fastapi import APIRouter

from app.api.auth import LoggedInUser
from app.services import connections
from app.services.connections import ConnectionsView, NewGithubWebhook, NewMcpAddress

router = APIRouter(prefix="/connections", tags=["connections"])


@router.get("")
async def get_connections(user: LoggedInUser) -> ConnectionsView:
    return connections.view_connections(user)


@router.post("/mcp-address")
async def create_mcp_address(user: LoggedInUser) -> NewMcpAddress:
    return await connections.create_mcp_address(user)


@router.post("/github-webhook")
async def create_github_webhook(user: LoggedInUser) -> NewGithubWebhook:
    return await connections.create_github_webhook(user)
