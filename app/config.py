from pydantic_settings import BaseSettings, SettingsConfigDict


# Each field is read on load from the environment variable of the same name.
class Settings(BaseSettings):
    # Real environment variables win over .env; .env is for local overrides only.
    model_config = SettingsConfigDict(env_file=".env")

    MONGO_URI: str = "mongodb://localhost:27017"
    MONGO_DB_NAME: str = "questline"
    # Set as a JSON list in the environment, e.g. ["https://app.example.com"].
    CORS_ALLOWED_ORIGINS: list[str] = ["http://localhost:3000"]
    # Encrypts users' API keys and webhook secrets; no default, since a known key protects nothing.
    SECRETS_ENCRYPTION_KEY: str
    # Host headers MCP accepts, against DNS rebinding; a deploy adds its public host name.
    MCP_ALLOWED_HOSTS: list[str] = ["127.0.0.1:*", "localhost:*", "[::1]:*"]


settings = Settings()  # type: ignore[call-arg]  # Values come from the environment.
