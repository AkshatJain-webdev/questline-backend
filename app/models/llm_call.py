from datetime import datetime
from typing import ClassVar

from app.models.base import AppDBModel


class LlmCall(AppDBModel):
    COLLECTION: ClassVar[str] = "llm_calls"

    # What the call was for, e.g. "generate_questions".
    purpose: str
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    created_at: datetime
