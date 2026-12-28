from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Real environment variables win over .env; .env is for local overrides only.
    model_config = SettingsConfigDict(env_file=".env")

    mongo_uri: str = "mongodb://localhost:27017"
    mongo_db_name: str = "questline"
    # Set as a JSON list in the environment, e.g. ["https://app.example.com"].
    cors_allowed_origins: list[str] = ["http://localhost:3000"]
    # When set, every /api request needs "Authorization: Bearer <token>". Always set it in a deploy.
    api_token: str | None = None
    # When set, MCP is served at /mcp/<secret> instead of /mcp, until OAuth arrives in M10.
    mcp_path_secret: str | None = None
    # Host headers MCP accepts, against DNS rebinding; a deploy adds its public host name.
    mcp_allowed_hosts: list[str] = ["127.0.0.1:*", "localhost:*", "[::1]:*"]
    # Signs GitHub's webhook calls; without it they are all refused.
    github_webhook_secret: str | None = None
    # Used with the key each user saves in Settings; the prices must match the model.
    llm_model: str = "claude-haiku-5-5"
    llm_input_usd_per_million: float = 0.10
    llm_output_usd_per_million: float = 0.50


settings = Settings()
