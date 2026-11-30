import io
import json
import urllib.error

import pytest

from onepass.errors import ProviderError
from onepass.providers import FakeProvider, OpenAICompatibleProvider, usage_from_provider_field


class _FakeResponse:
    def __init__(self, payload, status=200):
        if isinstance(payload, bytes):
            self._body = payload
        else:
            self._body = json.dumps(payload).encode("utf-8")
        self.status = status

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_usage_prefers_provider_field():
    usage = usage_from_provider_field(
        {"prompt_tokens": 4, "completion_tokens": 6, "total_tokens": 10},
        prompt="hello",
        text="world",
    )
    assert usage.prompt_tokens == 4
    assert usage.completion_tokens == 6
    assert usage.total_tokens == 10
    assert usage.source == "provider"


def test_usage_falls_back_to_labeled_estimate():
    usage = usage_from_provider_field(None, prompt="abcd", text="abcdefgh")
    assert usage.source == "estimated"
    assert usage.prompt_tokens == 1
    assert usage.completion_tokens == 2
    assert usage.total_tokens == 3


def test_usage_totals_when_provider_omits_total():
    usage = usage_from_provider_field(
        {"prompt_tokens": 2, "completion_tokens": 5},
        prompt="x",
        text="y",
    )
    assert usage.total_tokens == 7
    assert usage.source == "provider"


def test_openai_provider_makes_one_chat_completion_request():
    seen = {}

    def opener(request, timeout=None):
        seen["url"] = request.full_url
        seen["method"] = request.get_method()
        seen["body"] = json.loads(request.data.decode("utf-8"))
        seen["authorization"] = request.get_header("Authorization")
        seen["timeout"] = timeout
        return _FakeResponse(
            {
                "model": "demo-model",
                "choices": [{"message": {"content": "Hello back"}}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5},
            }
        )

    provider = OpenAICompatibleProvider(
        base_url="https://example.test/v1",
        api_key="sk-test-secret-key",
        model="demo-model",
        opener=opener,
    )
    result = provider.complete("Ping", max_tokens=16)
    assert seen["url"] == "https://example.test/v1/chat/completions"
    assert seen["method"] == "POST"
    assert seen["body"]["messages"] == [{"role": "user", "content": "Ping"}]
    assert seen["body"]["max_tokens"] == 16
    assert seen["authorization"] == "Bearer sk-test-secret-key"
    assert result.text == "Hello back"
    assert result.usage.source == "provider"
    assert result.usage.total_tokens == 5
    assert result.model == "demo-model"


def test_openai_provider_estimates_when_usage_is_missing():
    def opener(request, timeout=None):
        return _FakeResponse({"choices": [{"message": {"content": "abcdefgh"}}]})

    provider = OpenAICompatibleProvider(
        base_url="https://example.test/v1/",
        api_key="sk-test-secret-key",
        model="demo-model",
        opener=opener,
    )
    result = provider.complete("abcd")
    assert result.usage.source == "estimated"
    assert result.usage.prompt_tokens == 1
    assert result.usage.completion_tokens == 2


def test_openai_errors_redact_the_api_key():
    def opener(request, timeout=None):
        raise urllib.error.URLError("bad sk-test-secret-key in the failed request")

    provider = OpenAICompatibleProvider(
        base_url="https://example.test/v1",
        api_key="sk-test-secret-key",
        model="demo-model",
        opener=opener,
    )
    with pytest.raises(ProviderError) as exc:
        provider.complete("Ping")
    message = str(exc.value)
    assert "sk-test-secret-key" not in message
    assert "***" in message


def test_http_error_redacts_secret_from_body():
    def opener(request, timeout=None):
        raise urllib.error.HTTPError(
            url="https://example.test/v1/chat/completions",
            code=401,
            msg="unauthorized",
            hdrs=None,
            fp=io.BytesIO(b'{"error":"bad sk-test-secret-key"}'),
        )

    provider = OpenAICompatibleProvider(
        base_url="https://example.test/v1",
        api_key="sk-test-secret-key",
        model="demo-model",
        opener=opener,
    )
    with pytest.raises(ProviderError) as exc:
        provider.complete("Ping")
    assert "sk-test-secret-key" not in str(exc.value)
    assert "401" in str(exc.value)


def test_missing_api_key_is_refused():
    with pytest.raises(ProviderError, match="API key is not set"):
        OpenAICompatibleProvider(base_url="https://example.test/v1", api_key="", model="x")


def test_fake_provider_is_deterministic():
    first = FakeProvider().complete("same prompt")
    second = FakeProvider().complete("same prompt")
    assert first == second
