from typing import Protocol

from pydantic import BaseModel


# What came back from one call, the same for every provider.
class LlmAnswer(BaseModel):
    text: str
    input_tokens: int
    output_tokens: int
    # Why the text isn't a complete answer, e.g. it was cut off; None when it is.
    problem: str | None = None
    is_refusal: bool = False


# What a provider has to offer. Both raise ConflictError with a message for the user when a call fails.
class LlmAdapter(Protocol):
    # Costs nothing: only checks that the key is accepted and can use the model.
    async def check_api_key(self, api_key: str, model: str) -> None: ...

    # Asks for JSON in the shape of output_model; the caller validates it.
    async def complete(
        self,
        api_key: str,
        model: str,
        system: str,
        user_content: str,
        output_model: type[BaseModel],
    ) -> LlmAnswer: ...
