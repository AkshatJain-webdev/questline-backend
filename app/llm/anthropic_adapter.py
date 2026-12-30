import anthropic
from pydantic import BaseModel

from app.llm.adapter import LlmAnswer
from app.services.errors import ConflictError


class AnthropicAdapter:
    async def check_api_key(self, api_key: str, model: str) -> None:
        client = anthropic.AsyncAnthropic(api_key=api_key)
        try:
            await client.models.retrieve(model)
        except anthropic.AuthenticationError:
            raise ConflictError("Claude refused this API key") from None
        except (anthropic.NotFoundError, anthropic.PermissionDeniedError):
            raise ConflictError(f"This API key can't use {model}") from None
        except anthropic.APIStatusError as error:
            raise ConflictError(f"Couldn't check the key with Claude: {error.message}") from None
        except anthropic.APIConnectionError:
            raise ConflictError("Couldn't reach Claude to check the key") from None

    async def complete(
        self,
        api_key: str,
        model: str,
        system: str,
        user_content: str,
        output_model: type[BaseModel],
    ) -> LlmAnswer:
        client = anthropic.AsyncAnthropic(api_key=api_key)
        try:
            response = await client.messages.create(
                model=model,
                max_tokens=16000,
                system=system,
                messages=[{"role": "user", "content": user_content}],
                output_config={
                    "format": {
                        "type": "json_schema",
                        "schema": anthropic.transform_schema(output_model),
                    }
                },
            )
        except anthropic.AuthenticationError:
            raise ConflictError("Claude refused the saved API key; check it in Settings") from None
        except anthropic.APIStatusError as error:
            raise ConflictError(f"Claude returned an error: {error.message}") from None
        except anthropic.APIConnectionError:
            raise ConflictError("Couldn't reach Claude; try again") from None

        problem = None
        if response.stop_reason != "end_turn":
            problem = f"it stopped with {response.stop_reason} before a complete answer"
        return LlmAnswer(
            text="".join(block.text for block in response.content if block.type == "text"),
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            problem=problem,
            is_refusal=response.stop_reason == "refusal",
        )
