"""Errors raised by onepass."""

from __future__ import annotations


class OnePassError(Exception):
    """Base error for the onepass library."""


class BudgetExceeded(OnePassError):
    """The prompt alone exceeds the up-front token budget. No model call was made."""

    def __init__(self, message: str, *, prompt_tokens: int, budget: int) -> None:
        self.prompt_tokens = prompt_tokens
        self.budget = budget
        super().__init__(message)


class ProviderError(OnePassError):
    """The model provider failed. Secrets are never included in the message."""


class ChargeDenied(OnePassError):
    """The optional token charger refused this run."""

    def __init__(self, message: str, *, tokens: int | None = None, code: str | None = None) -> None:
        self.tokens = tokens
        self.code = code
        super().__init__(message)
