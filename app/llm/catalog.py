from enum import StrEnum

from pydantic import BaseModel


# Saved with every key, model choice and call, so adding a provider needs no data migration.
class LlmProvider(StrEnum):
    ANTHROPIC = "anthropic"


class LlmModel(BaseModel):
    id: str
    name: str
    description: str
    input_usd_per_million: float
    output_usd_per_million: float


class LlmProviderInfo(BaseModel):
    id: LlmProvider
    # What users know its models as, for messages and the Settings page.
    name: str
    company: str
    api_key_placeholder: str
    # Cheapest first; the first one is the default.
    models: list[LlmModel]


# Prices are the provider's list prices, used to estimate spend. To add a provider, add it here
# and give it an adapter in client.py.
LLM_PROVIDERS = {
    LlmProvider.ANTHROPIC: LlmProviderInfo(
        id=LlmProvider.ANTHROPIC,
        name="Claude",
        company="Anthropic",
        api_key_placeholder="sk-ant-...",
        # https://platform.claude.com/docs/en/about-claude/pricing, checked 2026-12-30
        models=[
            LlmModel(
                id="claude-haiku-5-5",
                name="Claude Haiku 5.5",
                description="Fastest and cheapest",
                input_usd_per_million=0.10,
                output_usd_per_million=0.50,
            ),
            LlmModel(
                id="claude-sonnet-5-6",
                name="Claude Sonnet 5.6",
                description="Balanced",
                input_usd_per_million=2.00,
                output_usd_per_million=10.00,
            ),
            LlmModel(
                id="claude-opus-5-6",
                name="Claude Opus 5.6",
                description="Most capable",
                input_usd_per_million=4.00,
                output_usd_per_million=20.00,
            ),
        ],
    )
}


def find_model(provider: LlmProvider, model_id: str) -> LlmModel | None:
    for model in LLM_PROVIDERS[provider].models:
        if model.id == model_id:
            return model
    return None


def default_model(provider: LlmProvider) -> LlmModel:
    return LLM_PROVIDERS[provider].models[0]
