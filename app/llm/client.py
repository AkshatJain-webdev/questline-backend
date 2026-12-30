from datetime import UTC, datetime
from pathlib import Path

import anthropic
from pydantic import BaseModel, ValidationError

from app.llm.catalog import LlmModel, LlmProvider
from app.models.llm_call import LlmCall
from app.services.errors import ConflictError

PROMPTS_DIRECTORY = Path(__file__).parent / "prompts"


async def spend_this_month_usd() -> float:
    month_start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    calls = await LlmCall.find({"created_at": {"$gte": month_start}})
    return sum(call.cost_usd for call in calls)


async def _log_call(purpose: str, model: LlmModel, usage: anthropic.types.Usage) -> None:
    cost_usd = (
        usage.input_tokens * model.input_usd_per_million
        + usage.output_tokens * model.output_usd_per_million
    ) / 1_000_000
    await LlmCall.insert(
        LlmCall(
            purpose=purpose,
            model=model.id,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cost_usd=cost_usd,
            created_at=datetime.now(UTC),
        )
    )


# Checks a key by looking up the chosen model, which costs nothing.
async def check_api_key(provider: LlmProvider, api_key: str, model: LlmModel) -> None:
    client = anthropic.AsyncAnthropic(api_key=api_key)
    try:
        await client.models.retrieve(model.id)
    except anthropic.AuthenticationError:
        raise ConflictError("Claude refused this API key") from None
    except (anthropic.NotFoundError, anthropic.PermissionDeniedError):
        raise ConflictError(f"This API key can't use {model.id}") from None
    except anthropic.APIStatusError as error:
        raise ConflictError(f"Couldn't check the key with Claude: {error.message}") from None
    except anthropic.APIConnectionError:
        raise ConflictError("Couldn't reach Claude to check the key") from None


# One schema-validated answer; an answer that doesn't validate gets one retry with the problem.
async def complete_json[OutputModel: BaseModel](
    purpose: str,
    prompt_name: str,
    user_content: str,
    output_model: type[OutputModel],
    api_key: str,
    model: LlmModel,
    monthly_cap_usd: float,
) -> OutputModel:
    if await spend_this_month_usd() >= monthly_cap_usd:
        raise ConflictError(
            f"This month's Claude spend has reached the ${monthly_cap_usd:.2f} cap set in Settings"
        )
    system = (PROMPTS_DIRECTORY / f"{prompt_name}.md").read_text(encoding="utf-8")
    client = anthropic.AsyncAnthropic(api_key=api_key)
    problem = ""
    for _ in range(2):
        content = (
            user_content
            if not problem
            else f"{user_content}\n\nYour last answer was rejected: {problem}"
        )
        try:
            response = await client.messages.parse(
                model=model.id,
                max_tokens=16000,
                system=system,
                messages=[{"role": "user", "content": content}],
                output_format=output_model,
            )
        except ValidationError as error:
            problem = str(error)
            continue
        except anthropic.AuthenticationError:
            raise ConflictError("Claude refused the saved API key; check it in Settings") from None
        except anthropic.APIStatusError as error:
            raise ConflictError(f"Claude returned an error: {error.message}") from None
        except anthropic.APIConnectionError:
            raise ConflictError("Couldn't reach Claude; try again") from None

        await _log_call(purpose, model, response.usage)
        if response.stop_reason == "refusal":
            raise ConflictError("Claude declined this request")
        if response.stop_reason == "end_turn" and response.parsed_output is not None:
            return response.parsed_output
        problem = f"it stopped with {response.stop_reason} before a complete answer"
    raise ConflictError(f"Claude's answer didn't match the expected format twice ({problem})")
