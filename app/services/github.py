from datetime import datetime

from pydantic import BaseModel, Field

from app.algorithms.commit_tags import commit_tags
from app.algorithms.lifecycle import needs_test_pass
from app.models.evidence import Evidence, EvidenceKind
from app.models.node import Node
from app.models.work_session import WorkSession, WorkSessionOutcome
from app.services.work_sessions import end_work_session


# The parts of GitHub's push payload the app uses.
class PushedCommit(BaseModel):
    url: str
    message: str
    timestamp: datetime


# Shown on GitHub's page for the delivery, so a mistyped slug can be found there.
class PushResult(BaseModel):
    # Slugs of the nodes that got a commit, once per commit.
    attached: list[str] = Field(default_factory=list)
    finished: list[str] = Field(default_factory=list)
    # Tagged done, but their required test isn't passed, so the timer keeps running.
    waiting_for_test: list[str] = Field(default_factory=list)
    unknown: list[str] = Field(default_factory=list)


async def record_push(commits: list[PushedCommit]) -> PushResult:
    result = PushResult()
    for commit in commits:
        title = commit.message.partition("\n")[0]
        for tag in commit_tags(commit.message):
            node = await Node.find_one({"slug": tag.slug})
            if node is None:
                result.unknown.append(tag.slug)
                continue
            # GitHub sends a commit again when it's redelivered or merged to another branch.
            if await Evidence.find_one({"node_id": node.id, "url": commit.url}):
                continue
            await Evidence.insert(
                Evidence(
                    node_id=node.id,
                    kind=EvidenceKind.COMMIT,
                    url=commit.url,
                    text=title,
                    created_at=commit.timestamp,
                )
            )
            result.attached.append(node.slug)

            work_session = await WorkSession.get_active()
            if not tag.done or work_session is None or work_session.node_id != node.id:
                continue
            if needs_test_pass(node):
                result.waiting_for_test.append(node.slug)
                continue
            await end_work_session(work_session.id, WorkSessionOutcome.DONE, None, title, None)
            result.finished.append(node.slug)
    return result
