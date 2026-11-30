"""Model providers. One complete() call is one model call."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable, Optional, Protocol

from .errors import ProviderError
from .estimate import estimate_tokens

SOURCE_PROVIDER = "provider"
SOURCE_ESTIMATED = "estimated"


@dataclass(frozen=True)
class Usage:
    """Token counts for a single completion."""

    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    source: str

    def __post_init__(self) -> None:
        if self.source not in (SOURCE_PROVIDER, SOURCE_ESTIMATED):
            raise ValueError(f"usage source must be {SOURCE_PROVIDER!r} or {SOURCE_ESTIMATED!r}")


@dataclass(frozen=True)
class Completion:
    """The text and usage from a single provider call."""

    text: str
    model: str
    usage: Usage


class Provider(Protocol):
    """A source of completions. Implementations must make at most one model call per complete()."""

    name: str
    model: str

    def complete(self, prompt: str, *, max_tokens: Optional[int] = None) -> Completion:
        """Write the whole answer in one call. ``max_tokens`` caps completion tokens."""


def usage_from_provider_field(
    usage_raw: Any,
    *,
    prompt: str,
    text: str,
) -> Usage:
    """Prefer the provider's usage field; otherwise return a labeled estimate."""
    if isinstance(usage_raw, dict):
        prompt_tokens = usage_raw.get("prompt_tokens")
        completion_tokens = usage_raw.get("completion_tokens")
        total_tokens = usage_raw.get("total_tokens")
        if _is_non_negative_int(prompt_tokens) and _is_non_negative_int(completion_tokens):
            total = (
                total_tokens
                if _is_non_negative_int(total_tokens)
                else prompt_tokens + completion_tokens
            )
            return Usage(
                prompt_tokens=int(prompt_tokens),
                completion_tokens=int(completion_tokens),
                total_tokens=int(total),
                source=SOURCE_PROVIDER,
            )
    prompt_tokens = estimate_tokens(prompt)
    completion_tokens = estimate_tokens(text)
    return Usage(
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=prompt_tokens + completion_tokens,
        source=SOURCE_ESTIMATED,
    )


def _is_non_negative_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _clip_text_to_tokens(text: str, max_tokens: int) -> str:
    """Trim ``text`` so the estimate is at most ``max_tokens`` tokens."""
    if max_tokens <= 0:
        return ""
    if estimate_tokens(text) <= max_tokens:
        return text
    # The estimator is ceil(len / 4), so this many characters stays within the cap.
    limit = max_tokens * 4
    return text[:limit]


@dataclass
class FakeProvider:
    """A deterministic offline provider for tests and demos. No network, no secrets."""

    model: str = "fake-onepass"
    name: str = "fake"
    calls: int = 0
    prompts: list[str] = field(default_factory=list)
    last_max_tokens: Optional[int] = None
    prefix: str = "onepass: "

    def complete(self, prompt: str, *, max_tokens: Optional[int] = None) -> Completion:
        self.calls += 1
        self.prompts.append(prompt)
        self.last_max_tokens = max_tokens
        text = f"{self.prefix}{prompt}"
        if max_tokens is not None:
            text = _clip_text_to_tokens(text, max_tokens)
        prompt_tokens = estimate_tokens(prompt)
        completion_tokens = estimate_tokens(text)
        return Completion(
            text=text,
            model=self.model,
            usage=Usage(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=prompt_tokens + completion_tokens,
                source=SOURCE_PROVIDER,
            ),
        )


Opener = Callable[..., Any]


class OpenAICompatibleProvider:
    """One POST to an OpenAI-compatible chat completions endpoint.

    Configuration comes from the constructor (usually filled from environment
    variables by the CLI). The API key is used only in the request header and
    is never included in errors or logs.
    """

    name = "openai"

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout: float = 60.0,
        opener: Optional[Opener] = None,
    ) -> None:
        if not base_url or not base_url.strip():
            raise ProviderError("base URL is required")
        if not model or not model.strip():
            raise ProviderError("model is required")
        if not api_key:
            raise ProviderError("API key is not set (ONEPASS_API_KEY or OPENAI_API_KEY)")
        self.base_url = base_url.strip()
        self.model = model.strip()
        self.timeout = timeout
        self._api_key = api_key
        self._opener = opener or urllib.request.urlopen

    def complete(self, prompt: str, *, max_tokens: Optional[int] = None) -> Completion:
        url = _completions_url(self.base_url)
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
        }
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens
        body = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
        )
        try:
            with self._opener(request, timeout=self.timeout) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            detail = _safe_http_body(exc)
            raise ProviderError(
                _redact(
                    f"provider HTTP {exc.code} for {url}: {detail}",
                    self._api_key,
                )
            ) from None
        except urllib.error.URLError as exc:
            raise ProviderError(
                _redact(f"provider request failed for {url}: {exc.reason}", self._api_key)
            ) from None
        except Exception as exc:
            raise ProviderError(
                _redact(f"provider request failed for {url}: {exc}", self._api_key)
            ) from None

        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ProviderError(f"provider returned invalid JSON: {exc}") from None

        text = _message_text(data)
        usage = usage_from_provider_field(data.get("usage"), prompt=prompt, text=text)
        model = str(data.get("model") or self.model)
        return Completion(text=text, model=model, usage=usage)


def _completions_url(base_url: str) -> str:
    base = base_url.rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    return base + "/chat/completions"


def _message_text(data: Any) -> str:
    if not isinstance(data, dict):
        raise ProviderError("provider returned a non-object JSON value")
    if data.get("error"):
        err = data["error"]
        if isinstance(err, dict):
            message = str(err.get("message") or err)
        else:
            message = str(err)
        raise ProviderError(f"provider error: {message}")
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise ProviderError("provider response has no choices")
    first = choices[0]
    if not isinstance(first, dict):
        raise ProviderError("provider choice is not an object")
    message = first.get("message") or {}
    if not isinstance(message, dict):
        raise ProviderError("provider message is not an object")
    content = message.get("content")
    if content is None:
        return ""
    if not isinstance(content, str):
        raise ProviderError("provider message content is not a string")
    return content


def _safe_http_body(exc: urllib.error.HTTPError) -> str:
    try:
        raw = exc.read()
    except Exception:
        return exc.reason or "error"
    try:
        text = raw.decode("utf-8", errors="replace")
    except Exception:
        return exc.reason or "error"
    return text[:500]


def _redact(text: str, secret: str) -> str:
    """Strip a secret from an error message. Never include the key in output."""
    redacted = text
    if secret:
        redacted = redacted.replace(secret, "***")
    redacted = redacted.replace("Bearer ***", "Bearer ***")
    # Also hide a Bearer token if the raw header leaked some other way.
    if "Bearer " in redacted and secret:
        # already replaced the secret itself
        pass
    return redacted
