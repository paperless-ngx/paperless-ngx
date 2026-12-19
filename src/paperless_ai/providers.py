"""Server-managed chat providers. Public model catalogs never include credentials."""

import hashlib
import logging
import re

import httpx
from django.core.cache import cache

from paperless.config import AIConfig
from paperless.models import ApplicationConfiguration
from paperless.models import LLMBackend
from paperless.network import create_pinned_httpx_client

logger = logging.getLogger(__name__)
MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,127}")

PROVIDERS = {
    "openai": ("OpenAI (ChatGPT)", "https://api.openai.com/v1"),
    "anthropic": ("Anthropic (Claude)", "https://api.anthropic.com/v1"),
    "mistral": ("Mistral", "https://api.mistral.ai/v1"),
}


def parse_models(value: str) -> list[str]:
    models = list(dict.fromkeys(x.strip() for x in value.split(",") if x.strip()))
    if len(models) > 30 or any(not MODEL_ID.fullmatch(model) for model in models):
        raise ValueError(
            "Enter up to 30 comma-separated model IDs (letters, digits, ., _, /, -).",
        )
    return models


def _mistral_models(api_key: str, *, refresh: bool) -> list[str]:
    """Only the picker refreshes the catalog. Chat requests validate against it."""
    key = "chat:mistral:" + hashlib.sha256(api_key.encode()).hexdigest()
    if refresh:
        url = PROVIDERS["mistral"][1] + "/models"
        try:
            with create_pinned_httpx_client(url, timeout=5) as client:
                response = client.get(
                    url,
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                response.raise_for_status()
                payload = response.json()
            if not isinstance(payload, dict) or not isinstance(
                payload.get("data"),
                list,
            ):
                raise ValueError("Invalid Mistral catalog")
            models = set()
            for item in payload["data"]:
                if not isinstance(item, dict):
                    continue
                model = item.get("id")
                caps = item.get("capabilities")
                if (
                    isinstance(model, str)
                    and MODEL_ID.fullmatch(model)
                    and isinstance(caps, dict)
                    and caps.get("completion_chat") is True
                    and caps.get("function_calling") is True
                ):
                    models.add(model)
        except (httpx.HTTPError, ValueError):
            logger.warning("Mistral model refresh failed, using cached catalog")
        else:
            cache.set(key, sorted(models), timeout=86400)
    return cache.get(key, [])


def available_chat_models(
    config: AIConfig | None = None,
    *,
    refresh: bool = False,
) -> dict:
    config = config or AIConfig()
    models = []
    if config.ai_enabled:
        if config.llm_backend:
            models.append(
                {
                    "id": "default",
                    "provider": "Configured backend",
                    "name": config.llm_model or "Default model",
                },
            )
        app = ApplicationConfiguration.objects.order_by("id").first()
        # A manually configured Mistral list takes precedence over discovery.
        if (
            config.llm_backend == LLMBackend.OPENAI_LIKE
            and (config.llm_endpoint or "").rstrip("/") == PROVIDERS["mistral"][1]
            and config.llm_api_key
            and not (app and app.chat_mistral_models)
        ):
            models.extend(
                {"id": f"default:{model}", "provider": "Mistral", "name": model}
                for model in _mistral_models(config.llm_api_key, refresh=refresh)
                if model != config.llm_model
            )
        if app:
            for provider, (label, _) in PROVIDERS.items():
                if not getattr(app, f"chat_{provider}_api_key"):
                    continue
                for model in parse_models(
                    getattr(app, f"chat_{provider}_models") or "",
                ):
                    models.append(
                        {"id": f"{provider}:{model}", "provider": label, "name": model},
                    )
    return {"models": models, "default_model": models[0]["id"] if models else None}


def apply_chat_model(config: AIConfig, selection: str) -> None:
    """Resolve only administrator-allowed models; never accept a client endpoint/key."""
    if selection not in {
        item["id"] for item in available_chat_models(config)["models"]
    }:
        raise ValueError(
            "This chat model is no longer available. Refresh the model list.",
        )
    if selection == "default":
        return
    provider, model = selection.split(":", 1)
    if provider == "default":
        config.llm_model = model
        return
    app = ApplicationConfiguration.objects.order_by("id").first()
    config.llm_backend = LLMBackend.OPENAI_LIKE
    config.llm_model = model
    config.llm_endpoint = PROVIDERS[provider][1]
    config.llm_api_key = getattr(app, f"chat_{provider}_api_key")
