from typing import Annotated

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, Field

from app.api.auth import require_github_signature
from app.services import github
from app.services.github import PushedCommit, PushResult

# GitHub can't log in, so its signature is checked instead.
router = APIRouter(
    prefix="/webhooks", tags=["webhooks"], dependencies=[Depends(require_github_signature)]
)


# Other events, such as the ping GitHub sends first, have no commits.
class GithubEvent(BaseModel):
    commits: list[PushedCommit] = Field(default_factory=list)


# The address names the user, and the signature proves the push is from their repository.
@router.post("/github/{user_id}")
async def receive_github_event(
    body: GithubEvent, x_github_event: Annotated[str, Header()]
) -> PushResult:
    if x_github_event != "push":
        return PushResult()
    return await github.record_push(body.commits)
