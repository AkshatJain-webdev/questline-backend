from enum import StrEnum
from typing import ClassVar, Self

from pydantic import BaseModel, Field, model_validator

from app.models.base import AppDBModel
from app.models.common import PyObjectId


class QuestionType(StrEnum):
    MCQ = "mcq"
    SHORT = "short"
    EXPLAIN = "explain"


class QuestionAuthor(StrEnum):
    # Generated in the app with the user's saved key.
    LLM = "llm"
    # Written by the user's own assistant over MCP.
    AGENT = "agent"


# What whoever writes a question provides; each type needs its own answer fields.
class QuestionContent(BaseModel):
    type: QuestionType
    prompt: str
    difficulty: int = Field(ge=1, le=3)
    choices: list[str] | None = None
    # Index into choices.
    correct_choice: int | None = None
    # Graded by normalised exact match, so each is a word, number or short phrase.
    accepted_answers: list[str] | None = None
    rubric: str | None = None

    @model_validator(mode="after")
    def check_answer_fields(self) -> Self:
        match self.type:
            case QuestionType.MCQ:
                if not self.choices or len(self.choices) < 2:
                    raise ValueError("An mcq question needs at least two choices")
                if self.correct_choice is None or not 0 <= self.correct_choice < len(self.choices):
                    raise ValueError("An mcq question needs correct_choice, an index into choices")
            case QuestionType.SHORT:
                if not self.accepted_answers:
                    raise ValueError("A short question needs accepted_answers")
            case QuestionType.EXPLAIN:
                if not self.rubric:
                    raise ValueError("An explain question needs a rubric")
        return self


class Question(AppDBModel, QuestionContent):
    COLLECTION: ClassVar[str] = "questions"

    node_id: PyObjectId
    created_by: QuestionAuthor
    # Tests pick the least used questions first.
    times_used: int = 0
