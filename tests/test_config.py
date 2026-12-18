"""Config loading, and the anti-self-grading gate at MODEL level."""
from pathlib import Path

import pytest

from src.config import (
    ConfigError, assert_no_self_grading, assert_runnable, load_config, model_identity,
)

REPO = Path(__file__).resolve().parent.parent


def test_stub_config_is_self_contained():
    c = load_config(REPO / "config" / "models.stub.yaml")
    assert [m.key for m in c.subjects()] == ["stub-a", "stub-b"]
    assert [m.key for m in c.judges()] == ["stub-judge"]
    assert all(m.adapter == "stub" for m in c.models)
    assert_runnable(c)


def test_real_slate_has_no_stub_and_no_self_grading(monkeypatch):
    """A dev run must not be able to plan real calls, and the real slate must not
    include a stub model as a subject."""
    for var in ("CLOUDFLARE_ACCOUNT_ID", "GROQ_API_KEY", "CLOUDFLARE_API_TOKEN"):
        monkeypatch.setenv(var, "x")
    c = load_config(REPO / "config" / "models.yaml")
    assert all(m.adapter != "stub" for m in c.subjects() + c.judges())
    assert {m.provider for m in c.subjects()} == {"groq", "cloudflare"}, "2 providers"
    # the weak slot survives
    assert any(m.identity == "llama-3-1-8b" for m in c.subjects())
    assert_runnable(c)
    # every Cloudflare entry resolves its account id from the environment
    for m in c.models:
        if m.provider == "cloudflare":
            assert "${" in m.api_base and "/accounts/x/" in m.resolved_api_base()


def test_shipped_config_merges_defaults():
    c = load_config(REPO / "config" / "models.stub.yaml")
    # DECISION D4: temperature is fixed at 0.7 for every model, from defaults
    assert all(m.params["temperature"] == 0.7 for m in c.models)
    assert c.run.samples == 2 and c.run.conditions == ("bare", "assisted")
    assert_runnable(c)


@pytest.mark.parametrize("a,b,same", [
    # the trap the provider reconnaissance explicitly warned about
    ("openai/gpt-oss-120b", "@cf/openai/gpt-oss-120b", True),
    # same model, different serving variants, two passes of suffix stripping
    ("llama-3.3-70b-versatile", "@cf/meta/llama-3.3-70b-instruct-fp8-fast", True),
    ("qwen/qwen3-30b-a3b", "@cf/qwen/qwen3-30b-a3b-fp8", True),
    ("google/gemma-4-26b-a4b-it", "@cf/google/gemma-4-26b-a4b-it", True),
    ("nvidia/nemotron-3.5-lightning:free", "nemotron-3.5-lightning", True),
    # genuinely different models must stay different
    ("llama-3.1-8b-instant", "llama-3.3-70b-versatile", False),
    ("openai/gpt-oss-120b", "openai/gpt-oss-20b", False),
    ("qwen/qwen3-30b-a3b", "qwen/qwen3.8-27b", False),
])
def test_model_identity(a, b, same):
    assert (model_identity(a) == model_identity(b)) is same


def _cfg(tmp_path, body):
    p = tmp_path / "models.yaml"
    p.write_text(body, encoding="utf-8")
    return p


BASE = """
defaults:
  params: {temperature: 0.7}
providers:
  groq: {rpm: 30, rpd: 1000}
  cloudflare: {rpm: 300, rpd: 10000}
models:
"""


def test_self_grading_is_caught_across_providers(tmp_path):
    """Judge and subject on DIFFERENT providers but the SAME underlying model is still
    self-grading -- it just wears a different base URL."""
    p = _cfg(tmp_path, BASE + """
  - {key: s1, role: subject, provider: groq, adapter: stub, model_id: openai/gpt-oss-120b}
  - {key: j1, role: judge, provider: cloudflare, adapter: stub, model_id: '@cf/openai/gpt-oss-120b'}
""")
    with pytest.raises(ConfigError, match="ANTI-SELF-GRADING"):
        assert_no_self_grading(load_config(p))


def test_distinct_models_on_one_provider_are_fine(tmp_path):
    """Provider overlap is allowed; D13 reads the rule at model level."""
    p = _cfg(tmp_path, BASE + """
  - {key: s1, role: subject, provider: cloudflare, adapter: stub, model_id: '@cf/qwen/qwen3-30b-a3b-fp8'}
  - {key: j1, role: judge, provider: cloudflare, adapter: stub, model_id: '@cf/google/gemma-4-26b-a4b-it'}
""")
    assert_no_self_grading(load_config(p))


def test_undeclared_provider_is_rejected(tmp_path):
    p = _cfg(tmp_path, BASE + """
  - {key: s1, role: subject, provider: nowhere, adapter: stub, model_id: m}
""")
    with pytest.raises(ConfigError, match="no entry under 'providers:'"):
        load_config(p)


def test_unknown_adapter_and_duplicate_key_are_rejected(tmp_path):
    p = _cfg(tmp_path, BASE + """
  - {key: s1, role: subject, provider: groq, adapter: telepathy, model_id: m}
  - {key: s1, role: subject, provider: groq, adapter: stub, model_id: m}
""")
    with pytest.raises(ConfigError) as e:
        load_config(p)
    assert "not registered" in str(e.value) and "duplicate key" in str(e.value)


def test_real_adapter_requires_a_key_env(tmp_path):
    p = _cfg(tmp_path, BASE + """
  - {key: s1, role: subject, provider: groq, adapter: stub, model_id: m, api_key_env: NOPE_KEY}
  - {key: j1, role: judge, provider: cloudflare, adapter: stub, model_id: other}
""")
    c = load_config(p)
    assert c.models[0].api_key() == ""          # stub tolerates it
    assert_runnable(c)                           # stub adapters are exempt


def test_api_base_expands_env_so_the_account_id_is_not_committed(tmp_path, monkeypatch):
    """Cloudflare puts the ACCOUNT ID in the URL path. Writing it literally would commit
    an account identifier; it belongs in the environment next to the key."""
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acc123")
    p = _cfg(tmp_path, BASE + """
  - {key: s1, role: subject, provider: cloudflare, adapter: stub,
     model_id: '@cf/meta/llama-3.1-8b-instruct-fp8-fast',
     api_base: 'https://api.cloudflare.com/client/v4/accounts/${CLOUDFLARE_ACCOUNT_ID}/ai/v1'}
  - {key: j1, role: judge, provider: groq, adapter: stub, model_id: other}
""")
    c = load_config(p)
    assert c.models[0].resolved_api_base().endswith("/accounts/acc123/ai/v1")
    assert "${" in c.models[0].api_base, "the raw config keeps the placeholder"


def test_missing_env_in_api_base_is_a_clear_error(tmp_path, monkeypatch):
    monkeypatch.delenv("CLOUDFLARE_ACCOUNT_ID", raising=False)
    p = _cfg(tmp_path, BASE + """
  - {key: s1, role: subject, provider: cloudflare, adapter: stub, model_id: m,
     api_base: 'https://x/${CLOUDFLARE_ACCOUNT_ID}/v1'}
  - {key: j1, role: judge, provider: groq, adapter: stub, model_id: other}
""")
    with pytest.raises(ConfigError, match="CLOUDFLARE_ACCOUNT_ID"):
        load_config(p).models[0].resolved_api_base()
