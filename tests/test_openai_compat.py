"""The adapter, driven by a fake transport. No network, no keys."""
import io
import json
import urllib.error

import pytest

from src.providers.openai_compat import OpenAICompatAdapter


class FakeResponse(io.BytesIO):
    def __init__(self, payload, headers=None, status=200):
        super().__init__(json.dumps(payload).encode())
        self.status = status
        self.headers = headers or {}

    def __enter__(self): return self
    def __exit__(self, *a): return False


def opener_returning(payload, headers=None):
    calls = []

    def _open(req, timeout=None):
        calls.append(json.loads(req.data.decode()))
        return FakeResponse(payload, headers)
    _open.calls = calls
    return _open


def opener_raising(status, payload, headers=None, then=None):
    calls = []

    def _open(req, timeout=None):
        calls.append(json.loads(req.data.decode()))
        if len(calls) == 1 or then is None:
            raise urllib.error.HTTPError(
                "u", status, "err", headers or {}, io.BytesIO(json.dumps(payload).encode()))
        return FakeResponse(then, headers)
    _open.calls = calls
    return _open


OK = {"model": "m", "choices": [{"message": {"content": "hello"}, "finish_reason": "stop"}],
      "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18}}


def adapter(opener):
    return OpenAICompatAdapter("https://api.example.com/v1/", "k", opener=opener)


def test_success_parses_text_usage_and_rate_headers():
    op = opener_returning(OK, {"X-RateLimit-Remaining-Requests": "997", "Retry-After": "2"})
    r = adapter(op).generate("m", "prompt", {"temperature": 0.7, "max_tokens": 64})
    assert r.ok and r.text == "hello" and r.finish_reason == "stop"
    assert r.usage.prompt_tokens == 11 and r.usage.total_tokens == 18
    assert r.params_sent["temperature"] == 0.7
    assert op.calls[0]["messages"] == [{"role": "user", "content": "prompt"}]
    # headers are lowercased and captured for usage logging
    assert r.raw["rate_limit_headers"]["x-ratelimit-remaining-requests"] == "997"


def test_reasoning_tokens_are_captured():
    payload = dict(OK, usage={"prompt_tokens": 10, "completion_tokens": 900,
                              "total_tokens": 910,
                              "completion_tokens_details": {"reasoning_tokens": 850}})
    r = adapter(opener_returning(payload)).generate("m", "p", {})
    assert r.usage.reasoning_tokens == 850


@pytest.mark.parametrize("status,retryable", [
    (429, True), (500, True), (503, True), (401, False), (404, False), (400, False),
])
def test_error_classification(status, retryable):
    op = opener_raising(status, {"error": {"message": "nope"}})
    r = adapter(op).generate("m", "p", {})
    assert not r.ok and r.retryable is retryable
    assert f"HTTP {status}" in r.error


def test_429_surfaces_retry_after():
    op = opener_raising(429, {"error": "slow down"}, {"Retry-After": "7"})
    r = adapter(op).generate("m", "p", {})
    assert "retry-after=7.0s" in r.error and r.retryable is True


def test_max_tokens_rename_is_retried_once_because_it_is_cosmetic():
    op = opener_raising(400, {"error": {"message": "Unsupported parameter: 'max_tokens'"}},
                        then=OK)
    r = adapter(op).generate("m", "p", {"temperature": 0.7, "max_tokens": 64})
    assert r.ok
    assert "max_tokens" not in op.calls[1] and op.calls[1]["max_completion_tokens"] == 64
    assert r.params_sent["max_completion_tokens"] == 64


def test_temperature_rejection_is_never_silently_adjusted():
    """D4 fixes temperature at 0.7 for every model so it is not a free variable inside
    the headline comparison. Auto-adjusting would reintroduce exactly that confound."""
    op = opener_raising(400, {"error": {"message": "temperature is not supported"}},
                        then=OK)
    r = adapter(op).generate("m", "p", {"temperature": 0.7})
    assert not r.ok and r.retryable is False
    assert len(op.calls) == 1, "must not retry with a different temperature"
    assert "DO NOT silently adjust" in r.error


def test_trailing_slash_in_base_url_is_handled():
    op = opener_returning(OK)
    OpenAICompatAdapter("https://x/v1/", "k", opener=op).generate("m", "p", {})
    # a doubled slash would 404 on several providers
    assert OpenAICompatAdapter("https://x/v1/", "k").api_base == "https://x/v1"


def test_empty_choices_does_not_crash():
    r = adapter(opener_returning({"choices": [], "usage": {}})).generate("m", "p", {})
    assert r.ok and r.text == ""


def test_user_agent_is_sent_and_is_not_pythons_default():
    """Cloudflare fronts Groq and rejects `Python-urllib/3.x` on signature with a 403
    and a body of 'error code: 1010'. The real run would hit this at call 1."""
    import urllib.request
    from src.providers.openai_compat import USER_AGENT

    captured = {}

    def _open(req, timeout=None):
        captured.update({k.lower(): v for k, v in req.header_items()})
        return FakeResponse(OK)

    adapter(_open).generate("m", "p", {})
    assert "python-urllib" not in captured["user-agent"].lower()
    assert captured["user-agent"] == USER_AGENT
    assert captured["accept"] == "application/json"


def test_cloudflare_block_is_reported_as_a_block_not_as_auth():
    op = opener_raising(403, {"raw": "error code: 1010\n"})
    r = adapter(op).generate("m", "p", {})
    assert not r.ok
    assert "Cloudflare block (error 1010)" in r.error
    assert "NOT an authentication failure" in r.error
    assert r.retryable is False          # retrying unchanged cannot help


def test_cloudflare_rate_limit_is_distinguished_from_provider_rate_limit():
    op = opener_raising(429, {"raw": "error code: 1015\n"})
    r = adapter(op).generate("m", "p", {})
    assert "rate limited by Cloudflare, not by the provider" in r.error
    assert r.retryable is True


def test_dns_and_transport_failures_are_retryable_not_fatal():
    """15 cells of a 480-cell run died on `getaddrinfo failed` because it fell through
    to the generic handler and was marked fatal. It is transient."""
    import urllib.error

    def _open(req, timeout=None):
        raise urllib.error.URLError("[Errno 11001] getaddrinfo failed")

    r = adapter(_open).generate("m", "p", {})
    assert not r.ok and r.retryable is True
    assert "transport" in r.error and "getaddrinfo" in r.error


def test_http_error_still_takes_precedence_over_url_error():
    """HTTPError subclasses URLError, so handler order matters -- a 404 must stay a
    fatal 404 and not be reclassified as a retryable transport failure."""
    r = adapter(opener_raising(404, {"error": "no such model"})).generate("m", "p", {})
    assert "HTTP 404" in r.error and r.retryable is False


def test_retry_after_is_carried_not_guessed():
    """Observed Retry-After values ran to 997s; no backoff curve would pick that."""
    r = adapter(opener_raising(429, {"e": 1}, {"Retry-After": "997"})).generate("m", "p", {})
    assert r.retry_after == 997.0 and r.retryable is True
