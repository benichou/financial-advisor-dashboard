"""Tests for the Anthropic / Bedrock provider factory."""

import os
from collections.abc import Iterator

import anthropic
import pytest
from anthropic.lib.bedrock import AnthropicBedrock

from financial_advisor_dashboard.config import settings as settings_module
from financial_advisor_dashboard.llm.client import make_anthropic_client, model_for_client


@pytest.fixture
def reset_aws_profile_env() -> Iterator[None]:
    """Snapshot AWS_PROFILE so tests don't leak it into each other."""
    original = os.environ.get("AWS_PROFILE")
    yield
    if original is None:
        os.environ.pop("AWS_PROFILE", None)
    else:
        os.environ["AWS_PROFILE"] = original


def test_make_client_returns_none_when_no_provider_configured(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(settings_module.settings, "anthropic_api_key", "")
    monkeypatch.setattr(settings_module.settings, "use_bedrock", False)
    assert make_anthropic_client() is None


def test_make_client_picks_direct_api_when_key_set(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Direct API takes precedence even if USE_BEDROCK is also true."""
    monkeypatch.setattr(settings_module.settings, "anthropic_api_key", "sk-ant-test-not-real")
    monkeypatch.setattr(settings_module.settings, "use_bedrock", True)
    client = make_anthropic_client()
    assert isinstance(client, anthropic.Anthropic)
    assert not isinstance(client, AnthropicBedrock)


def test_make_client_picks_bedrock_when_only_use_bedrock_set(  # type: ignore[no-untyped-def]
    monkeypatch, reset_aws_profile_env
) -> None:
    monkeypatch.setattr(settings_module.settings, "anthropic_api_key", "")
    monkeypatch.setattr(settings_module.settings, "use_bedrock", True)
    monkeypatch.setattr(settings_module.settings, "aws_profile", "")
    client = make_anthropic_client()
    assert isinstance(client, AnthropicBedrock)


def test_make_client_bridges_aws_profile_to_environ(  # type: ignore[no-untyped-def]
    monkeypatch, reset_aws_profile_env
) -> None:
    """When aws_profile is set in settings, it must land in os.environ so boto3 sees it."""
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    monkeypatch.setattr(settings_module.settings, "anthropic_api_key", "")
    monkeypatch.setattr(settings_module.settings, "use_bedrock", True)
    monkeypatch.setattr(settings_module.settings, "aws_profile", "test-profile")
    make_anthropic_client()
    assert os.environ.get("AWS_PROFILE") == "test-profile"


def test_make_client_does_not_override_exported_aws_profile(  # type: ignore[no-untyped-def]
    monkeypatch, reset_aws_profile_env
) -> None:
    """A shell-exported AWS_PROFILE should win over the .env value (setdefault)."""
    monkeypatch.setenv("AWS_PROFILE", "shell-exported")
    monkeypatch.setattr(settings_module.settings, "anthropic_api_key", "")
    monkeypatch.setattr(settings_module.settings, "use_bedrock", True)
    monkeypatch.setattr(settings_module.settings, "aws_profile", "from-dotenv")
    make_anthropic_client()
    assert os.environ.get("AWS_PROFILE") == "shell-exported"


def test_model_for_client_picks_short_id_for_direct_api(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(settings_module.settings, "claude_model", "claude-sonnet-4-5")
    fake = anthropic.Anthropic(api_key="sk-ant-test-not-real")
    assert model_for_client(fake) == "claude-sonnet-4-5"


def test_model_for_client_picks_bedrock_id_for_bedrock(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(
        settings_module.settings,
        "bedrock_model_id",
        "us.anthropic.claude-sonnet-4-5-20250929-v1:0",
    )
    # Construct AnthropicBedrock without making any AWS calls — instantiation
    # is local; auth only happens on .messages.create()
    fake = AnthropicBedrock(aws_region="us-west-2")
    assert model_for_client(fake) == "us.anthropic.claude-sonnet-4-5-20250929-v1:0"
