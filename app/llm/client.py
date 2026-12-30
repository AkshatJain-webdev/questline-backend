from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ValidationError

from app.llm.adapter import LlmAdapter, LlmAnswer
from app.llm.anthropic_adapter import AnthropicAdapter
from app.llm.catalog import LLM_PROVIDERS, LlmModel, LlmProvider
from app.models.llm_call import LlmCall
from app.models.user_settings import UserSettings
from app.services.errors import ConflictError

PROMPTS_DIRECTORY = Path(__file__).parent / "prompts"

ADAPTERS: dict[LlmProvider, LlmAdapter] = {LlmProvider.ANTHROPIC: AnthropicAdapter()}


async def spend_this_month_usd() -> float:
    month_start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    calls = await LlmCall.find({"created_at": {"$gte": month_start}})
    return sum(call.cost_usd for call in calls)


async def _log_call(
    purpose: str, provider: LlmProvider, model: LlmModel, answer: LlmAnswer
) -> None:
    cost_usd = (
        answer.input_tokens * model.input_usd_per_million
        + answer.output_tokens * model.output_usd_per_million
    ) / 1_000_000
    await LlmCall.insert(
        LlmCall(
            purpose=purpose,
            provider=provider,
            model=model.id,
            input_tokens=answer.input_tokens,
            output_tokens=answer.output_tokens,
            cost_usd=cost_usd,
            created_at=datetime.now(UTC),
        )
    )


async def check_api_key(provider: LlmProvider, api_key: str, model: LlmModel) -> None:
    await ADAPTERS[provider].check_api_key(api_key, model.id)


# One schema-validated answer from the user's chosen model, with their saved key. An answer that
# doesn't validate gets one retry with the problem.
async def complete_json[OutputModel: BaseModel](
    purpose: str,
    prompt_name: str,
    user_content: str,
    output_model: type[OutputModel],
    user_settings: UserSettings,
) -> OutputModel:
    api_key = user_settings.llm_api_key
    if api_key is None:
        raise ConflictError("Add your API key in Settings first")
    if await spend_this_month_usd() >= user_settings.llm_monthly_cap_usd:
        raise ConflictError(
            "This month's AI spend has reached the "
            f"${user_settings.llm_monthly_cap_usd:.2f} cap set in Settings"
        )
    provider = user_settings.llm_provider
    provider_name = LLM_PROVIDERS[provider].name
    model = user_settings.current_llm_model
    system = (PROMPTS_DIRECTORY / f"{prompt_name}.md").read_text(encoding="utf-8")
    problem = ""
    for _ in range(2):
        content = (
            user_content
            if not problem
            else f"{user_content}\n\nYour last answer was rejected: {problem}"
        )
        answer = await ADAPTERS[provider].complete(
            api_key, model.id, system, content, output_model
        )
        # Logged before validating, since a rejected answer is billed too.
        await _log_call(purpose, provider, model, answer)
        if answer.is_refusal:
            raise ConflictError(f"{provider_name} declined this request")
        if answer.problem is not None:
            problem = answer.problem
            continue
        try:
            return output_model.model_validate_json(answer.text)
        except ValidationError as error:
            problem = str(error)
    raise ConflictError(
        f"{provider_name}'s answer didn't match the expected format twice ({problem})"
    )
