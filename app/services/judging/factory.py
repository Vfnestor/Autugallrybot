import logging

from app.config import Config
from app.services.judging.base import ProviderConfigError
from app.services.judging.gemini_provider import GeminiProvider
from app.services.judging.openai_compatible_provider import OpenAICompatibleProvider


logger = logging.getLogger(__name__)


def _build_provider(name):
    if name == "gemini":
        key, model = Config.GEMINI_API_KEY, Config.GEMINI_MODEL
        env_names = "GEMINI_API_KEY / GEMINI_MODEL"
    elif name == "openrouter":
        key, model = Config.OPENROUTER_API_KEY, Config.OPENROUTER_MODEL
        env_names = "OPENROUTER_API_KEY / OPENROUTER_MODEL"
    elif name == "openai":
        key, model = Config.OPENAI_API_KEY, Config.OPENAI_MODEL
        env_names = "OPENAI_API_KEY / OPENAI_MODEL"
    else:
        raise ProviderConfigError(f"ارائه‌دهنده ناشناخته: {name}")

    if not key or not model:
        raise ProviderConfigError(
            f"{name}: متغیرهای {env_names} تنظیم نشده‌اند."
        )

    timeout = Config.AI_REQUEST_TIMEOUT
    if name == "gemini":
        return GeminiProvider(key, model, timeout)
    if name == "openrouter":
        return OpenAICompatibleProvider(
            "openrouter", "https://openrouter.ai/api/v1", key, model, timeout
        )
    return OpenAICompatibleProvider(
        "openai", "https://api.openai.com/v1", key, model, timeout
    )


def build_providers():
    """Primary first, then fallback. Unconfigured providers are skipped."""
    names = []
    for name in (Config.AI_PROVIDER, Config.AI_FALLBACK_PROVIDER):
        if name and name not in names:
            names.append(name)

    providers = []
    errors = []
    for name in names:
        try:
            providers.append(_build_provider(name))
        except ProviderConfigError as error:
            errors.append(str(error))
            logger.warning("AI provider skipped: %s", error)

    if not providers:
        raise ProviderConfigError(
            "\n".join(errors) or "هیچ ارائه‌دهنده هوش مصنوعی تنظیم نشده است."
        )
    return providers