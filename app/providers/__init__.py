import os
from typing import Optional
from config.settings import settings
from .base import BaseLLMProvider
from .mock_provider import MockProvider
from .openai_provider import OpenAIProvider
from .gemini_provider import GeminiProvider
from app.logging.logger import logger


def get_llm_provider(
    provider_name: Optional[str] = None,
    api_key: Optional[str] = None,
    model: Optional[str] = None
) -> BaseLLMProvider:
    """Factory to instantiate the configured LLM provider."""
    name = (provider_name or settings.ai_provider or "gemini").lower()
    gemini_key = api_key or settings.gemini_api_key or os.getenv("GEMINI_API_KEY")

    if name in ["gemini", "google"]:
        if gemini_key:
            return GeminiProvider(api_key=gemini_key, model=model)
        else:
            logger.info("No GEMINI_API_KEY provided yet; using Local Autonomous Engine until key is entered.")
            return MockProvider()
    elif name == "openai":
        return OpenAIProvider(api_key=api_key, model=model)
    elif name == "mock":
        return MockProvider()
    else:
        return MockProvider()


__all__ = [
    "BaseLLMProvider",
    "MockProvider",
    "OpenAIProvider",
    "GeminiProvider",
    "get_llm_provider",
]
