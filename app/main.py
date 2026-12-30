from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from mcp.server.transport_security import TransportSecuritySettings

from app.api import (
    accounts,
    changesets,
    connections,
    daily_brief,
    evidence,
    goals,
    interviews,
    knowledge_tests,
    nodes,
    picker,
    prerequisites,
    reviews,
    stats,
    user_settings,
    users,
    webhooks,
    work_sessions,
)
from app.api.auth import require_login
from app.config import settings
from app.db import client
from app.db import lifespan as db_lifespan
from app.mcp.personal_address import PersonalMcpAddress
from app.mcp.server import questline_mcp
from app.services.errors import AppError, handle_app_error, handle_request_validation_error

# Stateless: each MCP request stands alone, so no session is kept between calls.
mcp_app = questline_mcp.streamable_http_app(
    streamable_http_path="/mcp",
    stateless_http=True,
    transport_security=TransportSecuritySettings(
        allowed_hosts=settings.MCP_ALLOWED_HOSTS,
        # Browser-based MCP clients, such as the MCP Inspector, run locally.
        allowed_origins=["http://127.0.0.1:*", "http://localhost:*", "http://[::1]:*"],
    ),
)


# FastAPI doesn't run a mounted app's lifespan, so the MCP session manager starts here.
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    async with db_lifespan(app), questline_mcp.session_manager.run():
        yield


app = FastAPI(title="Questline API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ALLOWED_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)
api_router = APIRouter(prefix="/api", dependencies=[Depends(require_login)])
api_router.include_router(changesets.router)
api_router.include_router(connections.router)
api_router.include_router(daily_brief.router)
api_router.include_router(evidence.router)
api_router.include_router(goals.router)
api_router.include_router(interviews.router)
api_router.include_router(knowledge_tests.router)
api_router.include_router(nodes.router)
api_router.include_router(picker.router)
api_router.include_router(prerequisites.router)
api_router.include_router(reviews.router)
api_router.include_router(stats.router)
api_router.include_router(user_settings.router)
api_router.include_router(work_sessions.router)
app.include_router(api_router)
app.include_router(accounts.router, prefix="/api")
app.include_router(users.router, prefix="/api")
app.include_router(webhooks.router, prefix="/api")
# Starlette types every handler as taking Exception, though each only gets its own error type.
app.add_exception_handler(AppError, handle_app_error)  # type: ignore[arg-type]
app.add_exception_handler(
    RequestValidationError,
    handle_request_validation_error,  # type: ignore[arg-type]
)


@app.get("/health")
async def health() -> dict[str, str]:
    await client.admin.command("ping")
    return {"status": "ok", "mongo": "ok"}


app.mount("/mcp", PersonalMcpAddress(mcp_app))
