"""Select the model provider from the settings."""

from langchain_anthropic import ChatAnthropic
from langchain_core.language_models import BaseChatModel

from oncall_copilot.config import Settings, get_settings
from oncall_copilot.llm.claude_cli import ChatClaudeCLI

TIMEOUT_SECONDS = 120
MAX_TOKENS = 16_000


def chat_model(settings: Settings | None = None) -> BaseChatModel:
    """Return the model that the settings select.

    Call this function at startup. It raises an error if the credentials are missing, so that the app does not stop
    during an incident.
    """
    settings = settings or get_settings()
    if settings.llm_provider == "anthropic":
        if not settings.anthropic_api_key:
            raise ValueError("Set ANTHROPIC_API_KEY when LLM_PROVIDER=anthropic")
        return ChatAnthropic(
            model=settings.llm_model,
            api_key=settings.anthropic_api_key,
            max_tokens=MAX_TOKENS,
            timeout=TIMEOUT_SECONDS,
        )

    model = ChatClaudeCLI(
        model=settings.llm_model,
        oauth_token=settings.claude_code_oauth_token,
        timeout=TIMEOUT_SECONDS,
    )
    model.check_sign_in()
    return model
