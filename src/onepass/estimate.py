"""A clearly labeled estimate used when a provider does not report usage."""

from __future__ import annotations

import math

# A common rough rule of thumb: about four characters per token.
CHARS_PER_TOKEN = 4


def estimate_tokens(text: str) -> int:
    """Return a coarse token estimate for ``text``.

    Empty text is 0. Any non-empty text is at least 1. This is an estimate,
    not a provider usage count, and should be labeled as such when reported.
    """
    if not text:
        return 0
    return max(1, math.ceil(len(text) / CHARS_PER_TOKEN))
