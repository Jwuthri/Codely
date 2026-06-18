"""Maps a model id to the concrete Provider instance that serves it."""

from __future__ import annotations

import httpx

from .config import ModelInfo, ProviderConfig, available_models, load_providers
from .providers.anthropic import AnthropicProvider
from .providers.base import Provider
from .providers.openai_compat import OpenAICompatProvider

_KINDS = {"anthropic": AnthropicProvider, "openai": OpenAICompatProvider}


class Registry:
    def __init__(self) -> None:
        self.providers: list[ProviderConfig] = load_providers()
        self._by_model: dict[str, ProviderConfig] = {}
        self._instances: dict[str, Provider] = {}
        for p in self.providers:
            for m in p.models:
                self._by_model[m.id] = p

    def models(self) -> list[dict]:
        return available_models(self.providers)

    async def discover(self) -> int:
        """Pull live model lists from Ollama (/api/tags) and OpenRouter (/models)."""
        added = 0
        async with httpx.AsyncClient(timeout=httpx.Timeout(6.0)) as client:
            for p in self.providers:
                try:
                    if p.name == "ollama":
                        base = p.base_url.rsplit("/v1", 1)[0]
                        r = await client.get(f"{base}/api/tags")
                        names = [m["name"] for m in r.json().get("models", [])]
                    elif p.name == "openrouter" and p.available:
                        r = await client.get(f"{p.base_url.rstrip('/')}/models",
                                             headers={"Authorization": f"Bearer {p.api_key}"})
                        names = [m["id"] for m in r.json().get("data", [])][:300]
                    else:
                        continue
                except Exception:
                    continue
                have = {m.id for m in p.models}
                for name in names:
                    if name in have:
                        continue
                    p.models.append(ModelInfo(name, p.name, f"{p.name} · {name}", 32_768))
                    self._by_model[name] = p
                    added += 1
        return added

    def default_model(self) -> str | None:
        for m in self.models():
            if m["available"]:
                return m["id"]
        return self.models()[0]["id"] if self.models() else None

    def price(self, model_id: str) -> tuple[float, float]:
        cfg = self._by_model.get(model_id)
        if cfg is None:
            return (0.0, 0.0)
        for m in cfg.models:
            if m.id == model_id:
                return (m.price_in, m.price_out)
        return (0.0, 0.0)

    def fast_default(self, main_id: str) -> str:
        """Cheapest model in the same (key-available) provider — for sub-agents/background."""
        cfg = self._by_model.get(main_id)
        if cfg is not None and cfg.available and cfg.models:
            cheapest = min(cfg.models, key=lambda m: (m.price_out, m.price_in))
            return cheapest.id
        return main_id

    def first_available_other(self, model_id: str) -> str | None:
        """An available model that isn't model_id — used as a fallback on provider error."""
        for m in self.models():
            if m["available"] and m["id"] != model_id:
                return m["id"]
        return None

    def context(self, model_id: str) -> int:
        cfg = self._by_model.get(model_id)
        if cfg is not None:
            for m in cfg.models:
                if m.id == model_id:
                    return m.context
        return 200_000

    def provider_for(self, model_id: str) -> Provider:
        cfg = self._by_model.get(model_id)
        if cfg is None:
            raise KeyError(f"Unknown model: {model_id}")
        if cfg.name not in self._instances:
            self._instances[cfg.name] = _KINDS[cfg.kind](cfg)
        return self._instances[cfg.name]
