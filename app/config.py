from pydantic_settings import BaseSettings, SettingsConfigDict


# Each field is read on load from the environment variable of the same name.
class Settings(BaseSettings):
    # Real environment variables win over .env; .env is for local overrides only.
    model_config = SettingsConfigDict(env_file=".env")

    MONGO_DB_URI: str = "mongodb://localhost:27017"
    MONGO_DB_NAME: str = "questline"
    # Set as a JSON list in the environment, e.g. ["https://app.example.com"].
    CORS_ALLOWED_ORIGINS: list[str] = ["http://localhost:3000"]
    # Encrypts users' Claude keys and webhook secrets; no default, since a known key protects nothing.
    SECRETS_ENCRYPTION_KEY: str
    # Host headers MCP accepts, against DNS rebinding; a deploy adds its public host name.
    MCP_ALLOWED_HOSTS: list[str] = ["127.0.0.1:*", "localhost:*", "[::1]:*"]
    # Used with the key each user saves in Settings; the prices must match the model.
    LLM_MODEL: str = "claude-haiku-5-5"
    LLM_INPUT_USD_PER_MILLION: float = 0.10
    LLM_OUTPUT_USD_PER_MILLION: float = 0.50


settings = Settings()  # type: ignore[call-arg]  # Values come from the environment.
