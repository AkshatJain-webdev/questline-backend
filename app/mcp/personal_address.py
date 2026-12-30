from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.db import current_user_id
from app.services.connections import get_user_by_mcp_secret


# Serves /mcp/<secret>: finds whose address it is, then passes the request on to the MCP app at /mcp.
class PersonalMcpAddress:
    def __init__(self, mcp_app: ASGIApp) -> None:
        self.mcp_app = mcp_app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        mcp_secret = scope["path"].rpartition("/")[2]
        user = await get_user_by_mcp_secret(mcp_secret)
        if user is None:
            await PlainTextResponse("Not Found", status_code=404)(scope, receive, send)
            return
        # The MCP app handles the request in a new task, which starts with a copy of this value.
        current_user_id.set(user.id)
        await self.mcp_app({**scope, "path": "/mcp", "root_path": ""}, receive, send)
