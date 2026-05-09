"""Application configuration via pydantic-settings.

Reads from environment variables (or `.env` for local development).
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    # Database
    database_path: str = "dashboard.db"
    duckdb_threads: int = 4

    # API metadata
    api_title: str = "Financial Advisor Dashboard"
    api_version: str = "0.1.0"
    api_description: str = (
        "Backend for the Firm's Advisor Dashboard. Aggregates advisor, account, "
        "and security data into stats + entity endpoints for a frontend consumer."
    )
    cors_origins: list[str] = ["*"]

    # Behavior
    log_level: str = "INFO"

    # LLM (optional — endpoints fail open with RFC 7807 503 when no provider configured)
    # Provider selection precedence:
    #   1. ANTHROPIC_API_KEY set → direct Anthropic API
    #   2. else USE_BEDROCK=true → AWS Bedrock (uses standard boto3 credential chain:
    #      AWS_PROFILE, AWS_ACCESS_KEY_ID, IRSA, etc.)
    #   3. else → AI endpoints return 503
    anthropic_api_key: str = ""
    use_bedrock: bool = False
    aws_region: str = "us-west-2"
    aws_profile: str = ""  # named AWS profile for boto3 (e.g. "ds"); blank = default chain
    claude_model: str = "claude-sonnet-4-5"
    bedrock_model_id: str = "us.anthropic.claude-sonnet-4-5-20250929-v1:0"
    claude_max_tokens: int = 2048
    claude_max_tool_iterations: int = 6
    claude_token_budget_per_request: int = 30_000


settings = Settings()
