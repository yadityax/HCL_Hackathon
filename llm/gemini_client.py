"""Chat model factory via LangChain: OpenAI or Gemini, selected by LLM_PROVIDER in .env.

Both are configured for deterministic (temperature 0), retried calls and are used through
`with_structured_output`, so the rest of the pipeline is provider-independent.
"""
from functools import lru_cache

from langchain_core.language_models import BaseChatModel

from backend.core.config import get_settings


class LLMConfigurationError(RuntimeError):
    pass


@lru_cache(maxsize=4)
def get_chat_model(provider: str | None = None, model: str | None = None) -> BaseChatModel:
    settings = get_settings()
    provider = provider or settings.llm_provider

    if provider == "openai":
        if not settings.openai_api_key:
            raise LLMConfigurationError("OPENAI_API_KEY is not set. Add it to the .env file in the project root.")
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=model or settings.openai_model,
            temperature=settings.llm_temperature,
            api_key=settings.openai_api_key,
            max_retries=settings.llm_max_retries,  # retries 429 / transient errors with backoff
            timeout=60,
        )

    if provider == "gemini":
        if not settings.google_api_key:
            raise LLMConfigurationError("GOOGLE_API_KEY is not set. Add it to the .env file in the project root.")
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=model or settings.gemini_model,
            temperature=settings.llm_temperature,
            google_api_key=settings.google_api_key,
            max_retries=settings.llm_max_retries,
            thinking_budget=settings.llm_thinking_budget,
            timeout=60,
        )

    raise LLMConfigurationError(f"Unknown LLM_PROVIDER '{provider}'. Use 'openai' or 'gemini'.")
