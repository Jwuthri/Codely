"""Provider + model configuration.

BYOK by design: every provider reads its key from an environment variable, and
nothing is hard-wired to a single vendor. Users can extend or override the
defaults with a JSON file at ./.codely/config.json or ~/.codely/config.json.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ModelInfo:
    id: str  # value sent to the provider AND shown in the picker
    provider: str
    label: str
    context: int = 200_000
    price_in: float = 0.0  # USD per million input tokens
    price_out: float = 0.0  # USD per million output tokens


@dataclass
class ProviderConfig:
    name: str
    kind: str  # "anthropic" | "openai"  (openai == OpenAI-compatible)
    base_url: str
    api_key_env: str | None
    models: list[ModelInfo] = field(default_factory=list)
    extra_headers: dict[str, str] = field(default_factory=dict)
    requires_key: bool = True

    @property
    def api_key(self) -> str | None:
        return os.environ.get(self.api_key_env) if self.api_key_env else None

    @property
    def available(self) -> bool:
        return (not self.requires_key) or bool(self.api_key)


def _default_providers() -> list[ProviderConfig]:
    return [
        ProviderConfig(
            name="anthropic",
            kind="anthropic",
            base_url="https://api.anthropic.com",
            api_key_env="ANTHROPIC_API_KEY",
            models=[
                ModelInfo("claude-opus-4-8", "anthropic", "Claude Opus 4.8", 200_000, 5.0, 25.0),
                ModelInfo("claude-sonnet-4-6", "anthropic", "Claude Sonnet 4.6", 1_000_000, 3.0, 15.0),
                ModelInfo("claude-haiku-4-5", "anthropic", "Claude Haiku 4.5", 200_000, 1.0, 5.0),
            ],
        ),
        ProviderConfig(
            name="openai",
            kind="openai",
            base_url="https://api.openai.com/v1",
            api_key_env="OPENAI_API_KEY",
            models=[
                ModelInfo("gpt-5.5", "openai", "OpenAI GPT-5.5", 400_000, 1.25, 10.0),
                ModelInfo("gpt-4o", "openai", "OpenAI GPT-4o", 128_000, 2.5, 10.0),
            ],
        ),
        ProviderConfig(
            name="openrouter",
            kind="openai",
            base_url="https://openrouter.ai/api/v1",
            api_key_env="OPENROUTER_API_KEY",
            models=[
                ModelInfo("anthropic/claude-sonnet-4.6", "openrouter", "OR · Claude Sonnet 4.6", 1_000_000),
                ModelInfo("openai/gpt-5.5", "openrouter", "OR · GPT-5.5", 400_000),
                ModelInfo("deepseek/deepseek-chat", "openrouter", "OR · DeepSeek", 128_000),
            ],
        ),
        ProviderConfig(
            name="deepseek",
            kind="openai",
            base_url="https://api.deepseek.com/v1",
            api_key_env="DEEPSEEK_API_KEY",
            models=[ModelInfo("deepseek-chat", "deepseek", "DeepSeek Chat", 128_000, 0.28, 0.42)],
        ),
        ProviderConfig(
            name="ollama",
            kind="openai",
            base_url=os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1"),
            api_key_env=None,
            requires_key=False,
            models=[
                ModelInfo("qwen2.5-coder:7b", "ollama", "Ollama · Qwen2.5-Coder 7B", 32_768),
                ModelInfo("llama3.1:8b", "ollama", "Ollama · Llama 3.1 8B", 128_000),
            ],
        ),
    ]


def _merge_override(providers: list[ProviderConfig], data: dict) -> None:
    """Shallow-merge a user config file. Supports adding providers and models."""
    by_name = {p.name: p for p in providers}
    for pd in data.get("providers", []):
        name = pd["name"]
        models = [
            ModelInfo(
                m["id"], name, m.get("label", m["id"]), m.get("context", 200_000),
                m.get("price_in", 0.0), m.get("price_out", 0.0),
            )
            for m in pd.get("models", [])
        ]
        if name in by_name:
            existing = by_name[name]
            existing.base_url = pd.get("base_url", existing.base_url)
            existing.api_key_env = pd.get("api_key_env", existing.api_key_env)
            if models:
                existing.models.extend(models)
        else:
            providers.append(
                ProviderConfig(
                    name=name,
                    kind=pd.get("kind", "openai"),
                    base_url=pd["base_url"],
                    api_key_env=pd.get("api_key_env"),
                    requires_key=pd.get("requires_key", bool(pd.get("api_key_env"))),
                    models=models,
                    extra_headers=pd.get("extra_headers", {}),
                )
            )


def load_providers() -> list[ProviderConfig]:
    providers = _default_providers()
    for path in (Path.cwd() / ".codely" / "config.json", Path.home() / ".codely" / "config.json"):
        if path.is_file():
            try:
                _merge_override(providers, json.loads(path.read_text()))
            except (json.JSONDecodeError, KeyError):
                pass
    return providers


def available_models(providers: list[ProviderConfig]) -> list[dict]:
    """Flat model list for the picker — only models whose provider is usable."""
    out: list[dict] = []
    for p in providers:
        for m in p.models:
            out.append(
                {
                    "id": m.id,
                    "provider": p.name,
                    "label": m.label,
                    "context": m.context,
                    "available": p.available,
                    "price_in": m.price_in,
                    "price_out": m.price_out,
                }
            )
    return out
