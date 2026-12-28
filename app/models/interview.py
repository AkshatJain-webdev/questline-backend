from datetime import datetime
from enum import StrEnum
from typing import ClassVar

from pydantic import BaseModel, Field

from app.models.base import AppDBModel
from app.models.common import MongoDate, PyObjectId


class MatchSource(StrEnum):
    HEURISTIC = "heuristic"
    # The user's assistant, over MCP.
    ASSISTANT = "assistant"


# A node worth preparing for the interview.
class InterviewMatch(BaseModel):
    node_id: PyObjectId
    match: float = Field(ge=0, le=1)
    reason: str


class Interview(AppDBModel):
    COLLECTION: ClassVar[str] = "interviews"

    company: str = Field(min_length=1)
    round_date: MongoDate
    jd_text: str
    # Best match first.
    matches: list[InterviewMatch] = Field(default_factory=list)
    matched_by: MatchSource = MatchSource.HEURISTIC
    created_at: datetime
