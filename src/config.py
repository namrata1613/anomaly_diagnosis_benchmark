"""Load and validate config/models.yaml.

Adding a model is a block in that file plus an environment variable. Nothing here is
hardcoded to a provider.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

import yaml

from src.providers import registry

CONFIG_VERSION = "1.0.0"
ROLES: tuple[str, ...] = ("subject", "judge")

# Quantisation / serving-variant suffixes that do not change model identity.
_VARIANT_SUFFIXES = ("-fp8-fast", "-fp8", "-awq", "-int8", "-int4", "-gguf", "-bf16",
                     "-instant", "-versatile", "-preview", "-turbo", ":free",
                     "-instruct", "-chat", "-it", "-hf")


class ConfigError(RuntimeError):
    pass


def model_identity(model_id: str) -> str:
    """Normalise a model id to its underlying-model identity.

    D13 reads anti-self-grading at MODEL level, not provider level. Groq's
    `openai/gpt-oss-120b` and Cloudflare's `@cf/openai/gpt-oss-120b` are the same model
    behind two endpoints; using one to judge the other is self-grading wearing a
    different base URL, and the provider reconnaissance flagged exactly that trap.
    """
    name = str(model_id).strip().lower().lstrip("@")
    name = name.rsplit("/", 1)[-1]
    # Repeat until stable: `llama-3.3-70b-instruct-fp8-fast` needs two passes, and a
    # single pass would make it look like a different model from `llama-3.3-70b`.
    changed = True
    while changed:
        changed = False
        for suffix in _VARIANT_SUFFIXES:
            if name.endswith(suffix) and len(name) > len(suffix):
                name = name[: -len(suffix)]
                changed = True
    return re.sub(r"[^a-z0-9]+", "-", name).strip("-")


@dataclass(frozen=True)
class ProviderLimits:
    name: str
    rpm: int = 60
    rpd: int = 100_000
    max_concurrency: int = 2
    # Cloudflare's real ceiling. 0 means "no cost cap for this provider".
    daily_cost_units: float = 0.0


def expand_env(text: str) -> str:
    """Expand ${VAR} in a config value.

    Cloudflare puts the ACCOUNT ID in the URL path. Writing it literally would commit
    an account identifier to the repository, so api_base carries ${CLOUDFLARE_ACCOUNT_ID}
    and it is resolved from the environment at load time, alongside the key.
    """
    def sub(m):
        name = m.group(1)
        value = os.environ.get(name)
        if value is None:
            raise ConfigError(f"api_base references ${{{name}}} but it is not set")
        return value
    return re.sub(r"\$\{([A-Z0-9_]+)\}", sub, str(text))


@dataclass(frozen=True)
class ModelSpec:
    key: str
    role: str
    provider: str
    adapter: str
    model_id: str
    api_base: str = ""
    api_key_env: str = ""
    tier: str = "free"
    enabled: bool = True
    params: Mapping[str, Any] = field(default_factory=dict)

    @property
    def identity(self) -> str:
        return model_identity(self.model_id)

    def resolved_api_base(self) -> str:
        return expand_env(self.api_base) if self.api_base else ""

    def api_key(self) -> str:
        return os.environ.get(self.api_key_env, "") if self.api_key_env else ""


@dataclass(frozen=True)
class RunConfig:
    samples: int = 2
    conditions: tuple[str, ...] = ("bare", "assisted")
    prompt_template_version: str = "v1"


@dataclass(frozen=True)
class Config:
    models: tuple[ModelSpec, ...]
    providers: Mapping[str, ProviderLimits]
    run: RunConfig
    path: Path

    def subjects(self) -> tuple[ModelSpec, ...]:
        return tuple(m for m in self.models if m.role == "subject" and m.enabled)

    def judges(self) -> tuple[ModelSpec, ...]:
        return tuple(m for m in self.models if m.role == "judge" and m.enabled)

    def limits(self, provider: str) -> ProviderLimits:
        return self.providers.get(provider, ProviderLimits(provider))


def load_config(path: str | Path) -> Config:
    path = Path(path)
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}

    defaults = (raw.get("defaults") or {}).get("params") or {}
    providers: dict[str, ProviderLimits] = {}
    for name, spec in (raw.get("providers") or {}).items():
        spec = spec or {}
        providers[name] = ProviderLimits(name, int(spec.get("rpm", 60)),
                                         int(spec.get("rpd", 100_000)),
                                         int(spec.get("max_concurrency", 2)),
                                         float(spec.get("daily_cost_units", 0) or 0))

    models: list[ModelSpec] = []
    errors: list[str] = []
    seen: set[str] = set()
    for i, entry in enumerate(raw.get("models") or []):
        entry = entry or {}
        key = str(entry.get("key", "")).strip()
        where = f"models[{i}]" + (f" ({key})" if key else "")
        if not key:
            errors.append(f"{where}: missing 'key'"); continue
        if key in seen:
            errors.append(f"{where}: duplicate key"); continue
        seen.add(key)
        role = str(entry.get("role", "subject"))
        if role not in ROLES:
            errors.append(f"{where}: role must be one of {ROLES}")
        adapter = str(entry.get("adapter", ""))
        if adapter not in registry.available():
            errors.append(f"{where}: adapter {adapter!r} is not registered "
                          f"(available: {registry.available()})")
        provider = str(entry.get("provider", ""))
        if provider and provider not in providers:
            errors.append(f"{where}: provider {provider!r} has no entry under 'providers:' "
                          "— rate limits are account-level and must be declared")
        if not str(entry.get("model_id", "")).strip():
            errors.append(f"{where}: missing 'model_id'")
        if adapter != "stub" and not str(entry.get("api_key_env", "")).strip():
            errors.append(f"{where}: missing 'api_key_env'")

        params = dict(defaults)
        params.update(entry.get("params") or {})
        models.append(ModelSpec(
            key=key, role=role, provider=provider, adapter=adapter,
            model_id=str(entry.get("model_id", "")), api_base=str(entry.get("api_base", "")),
            api_key_env=str(entry.get("api_key_env", "")), tier=str(entry.get("tier", "free")),
            enabled=bool(entry.get("enabled", True)), params=params))

    if errors:
        raise ConfigError(f"{path}:\n  " + "\n  ".join(errors))

    run_raw = raw.get("run") or {}
    run = RunConfig(samples=int(run_raw.get("samples", 2)),
                    conditions=tuple(run_raw.get("conditions") or ("bare", "assisted")),
                    prompt_template_version=str(run_raw.get("prompt_template_version", "v1")))
    return Config(tuple(models), providers, run, path)


def assert_no_self_grading(config: Config) -> None:
    """Hard gate. A judge must not be any evaluated model (D13, model level)."""
    subject_identity = {m.identity: m.key for m in config.subjects()}
    clashes = [(j.key, j.model_id, subject_identity[j.identity])
               for j in config.judges() if j.identity in subject_identity]
    if clashes:
        lines = "\n  ".join(
            f"judge {jk!r} ({mid}) is the same underlying model as subject {sk!r}"
            for jk, mid, sk in clashes)
        raise ConfigError(
            "ANTI-SELF-GRADING VIOLATION:\n  " + lines +
            "\n  Self-preference bias is well documented and a reviewer will raise it. "
            "Either change the judge, or run a second judge from a different provider "
            "over the full set and report inter-judge agreement.")


def assert_runnable(config: Config) -> None:
    assert_no_self_grading(config)
    problems = []
    if not config.subjects():
        problems.append("no enabled subject models")
    if not config.judges():
        problems.append("no enabled judge models")
    for m in config.models:
        if m.enabled and m.adapter != "stub" and not m.api_key():
            problems.append(f"model {m.key!r} is enabled but ${m.api_key_env} is unset")
    if problems:
        raise ConfigError("config is not runnable:\n  " + "\n  ".join(problems))
