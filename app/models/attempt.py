from datetime import datetime
from typing import ClassVar

from pydantic import BaseModel, Field

from app.models.base import AppDBModel
from app.models.common import PyObjectId


class QuestionResult(BaseModel):
    question_id: PyObjectId
    answer: str
    # 0 to 1; empty while an explain answer waits for a grade.
    score: float | None = Field(default=None, ge=0, le=1)
    feedback: str = ""


# One go at a test. The score and pass are set once every answer has a grade.
class Attempt(AppDBModel):
    COLLECTION: ClassVar[str] = "attempts"

    knowledge_test_id: PyObjectId
    results: list[QuestionResult]
    # 0 to 100.
    score: int | None = None
    passed: bool | None = None
    submitted_at: datetime
    graded_at: datetime | None = None
    # Why grading with the saved Claude key failed; the attempt then waits for a grade over MCP.
    grading_error: str | None = None
