"""Anthropic client factory + the single `invoke` boundary that maps SDK
exceptions to RFC 7807 `APIError` subclasses.

The client lives on `app.state.anthropic_client` (set in the lifespan) and
is injected into routers via FastAPI `Depends`, mirroring how the DuckDB
connection is wired. `invoke()` is a pure function that takes the client as
a parameter — testable without mutating any module-level state.

Provider selection (mirrors the lppa-engine `_build_client()` shape):
    1. ANTHROPIC_API_KEY set       → direct Anthropic API
    2. else USE_BEDROCK=true       → AWS Bedrock via boto3 credential chain
    3. else                        → returns None, AI endpoints serve 503
"""

import os
from typing import Any

import anthropic
from anthropic.lib.bedrock import AnthropicBedrock
from botocore.exceptions import BotoCoreError, ClientError

from financial_advisor_dashboard.api.errors import (
    LLMRateLimitedError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from financial_advisor_dashboard.config.logging import get_logger
from financial_advisor_dashboard.config.settings import settings

log = get_logger("llm.client")

AnthropicProvider = anthropic.Anthropic | AnthropicBedrock


def make_anthropic_client() -> AnthropicProvider | None:
    """Construct the SDK client at app startup. Returns None if no provider configured.

    Called once from the FastAPI lifespan and stored on `app.state`. Returning
    None lets the rest of the API boot fine; LLM endpoints will return 503.
    """
    if settings.anthropic_api_key:
        log.info("llm_provider", provider="direct_api", model=settings.claude_model)
        return anthropic.Anthropic(
            api_key=settings.anthropic_api_key,
            max_retries=5,
            timeout=30.0,
        )
    if settings.use_bedrock:
        # Bridge `.env` → process env so boto3's default credential chain sees
        # the named profile (pydantic-settings reads .env for its own fields
        # but does NOT push values into os.environ). `setdefault` respects an
        # already-exported AWS_PROFILE in the shell.
        if settings.aws_profile:
            os.environ.setdefault("AWS_PROFILE", settings.aws_profile)
        log.info(
            "llm_provider",
            provider="bedrock",
            region=settings.aws_region,
            profile=settings.aws_profile or "(default chain)",
            model=settings.bedrock_model_id,
        )
        return AnthropicBedrock(
            aws_region=settings.aws_region,
            max_retries=5,
            timeout=30.0,
        )
    log.info("llm_disabled", reason="no provider configured")
    return None


def model_for_client(client: AnthropicProvider) -> str:
    """Pick the right model id string for the client kind.

    Direct API uses short ids (`claude-sonnet-4-5`); Bedrock uses the
    fully-qualified inference profile id (`us.anthropic.claude-sonnet-4-5-...`).
    """
    if isinstance(client, AnthropicBedrock):
        return settings.bedrock_model_id
    return settings.claude_model


def invoke(
    client: AnthropicProvider,
    *,
    system: list[dict[str, Any]],
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
    max_tokens: int | None = None,
) -> anthropic.types.Message:
    """Single boundary for all Anthropic calls.

    Catches every SDK exception and re-raises as an `APIError` subclass that
    the FastAPI error middleware already knows how to render as RFC 7807.
    """
    kwargs: dict[str, Any] = {
        "model": model_for_client(client),
        "max_tokens": max_tokens or settings.claude_max_tokens,
        "system": system,
        "messages": messages,
    }
    if tools:
        kwargs["tools"] = tools

    try:
        return client.messages.create(**kwargs)
    except (anthropic.APIConnectionError, anthropic.APITimeoutError) as e:
        log.warning("llm_timeout", error=str(e))
        raise LLMTimeoutError("AI assistant connection timed out") from e
    except anthropic.RateLimitError as e:
        retry_after = (
            e.response.headers.get("retry-after") if getattr(e, "response", None) else None
        )
        log.warning("llm_rate_limited", retry_after=retry_after)
        raise LLMRateLimitedError(
            "AI assistant is currently rate-limited", retry_after=retry_after
        ) from e
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as e:
        log.error("llm_auth_failed", error=str(e))
        raise LLMUnavailableError("AI assistant authentication failed") from e
    except anthropic.BadRequestError as e:
        # Programmer error in tool schemas / prompt construction. Log loudly.
        log.error("llm_bad_request", error=str(e))
        raise LLMUnavailableError("AI assistant request rejected") from e
    except anthropic.APIStatusError as e:
        log.error("llm_api_status_error", status=e.status_code, error=str(e))
        raise LLMUnavailableError("AI assistant returned an error") from e
    except ClientError as e:
        # AWS service-level errors (Bedrock path only). Throttling → 429, rest → 503.
        code = e.response.get("Error", {}).get("Code", "")
        if code in {"ThrottlingException", "TooManyRequestsException"}:
            log.warning("llm_bedrock_throttled", error_code=code)
            raise LLMRateLimitedError("Bedrock is rate-limiting requests") from e
        log.error("llm_bedrock_client_error", error_code=code, error=str(e))
        raise LLMUnavailableError(f"AWS Bedrock error ({code or 'unknown'})") from e
    except BotoCoreError as e:
        # boto3 config / credential failures (Bedrock path only) — most often
        # ProfileNotFound, NoCredentialsError, SSOTokenLoadError.
        log.error("llm_bedrock_config_error", error_type=type(e).__name__, error=str(e))
        raise LLMUnavailableError(
            f"AWS Bedrock credentials/config issue ({type(e).__name__})"
        ) from e
