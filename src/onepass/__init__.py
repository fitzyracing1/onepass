"""One-pass AI: one model call, with a token meter."""

from .charger import Charger, ChargeReceipt, FakeCharger
from .complete import RunResult, complete
from .errors import BudgetExceeded, ChargeDenied, OnePassError, ProviderError
from .estimate import estimate_tokens
from .ledger import Ledger
from .providers import Completion, FakeProvider, OpenAICompatibleProvider, Provider, Usage

__version__ = "0.1.0"

__all__ = [
    "BudgetExceeded",
    "ChargeDenied",
    "ChargeReceipt",
    "Charger",
    "Completion",
    "FakeCharger",
    "FakeProvider",
    "Ledger",
    "OnePassError",
    "OpenAICompatibleProvider",
    "Provider",
    "ProviderError",
    "RunResult",
    "Usage",
    "__version__",
    "complete",
    "estimate_tokens",
]
