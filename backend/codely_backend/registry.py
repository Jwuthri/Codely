"""Maps a model id to the concrete Provider instance that serves it."""

from __future__ import annotations

from .config import ProviderConfig, available_models, load_providers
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

    def provider_for(self, model_id: str) -> Provider:
        cfg = self._by_model.get(model_id)
        if cfg is None:
            raise KeyError(f"Unknown model: {model_id}")
        if cfg.name not in self._instances:
            self._instances[cfg.name] = _KINDS[cfg.kind](cfg)
        return self._instances[cfg.name]
