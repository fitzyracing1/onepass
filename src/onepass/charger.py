"""Optional hook that charges a run. A fake charger is used in tests."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Optional, Protocol

from .errors import ChargeDenied


@dataclass(frozen=True)
class ChargeReceipt:
    """A record of tokens charged for one run."""

    amount: str
    good: str
    quantity: int
    balance_after: Optional[str] = None
    metadata: Optional[dict[str, Any]] = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "amount": self.amount,
            "good": self.good,
            "quantity": self.quantity,
        }
        if self.balance_after is not None:
            data["balance_after"] = self.balance_after
        if self.metadata:
            data["metadata"] = dict(self.metadata)
        return data


class Charger(Protocol):
    """Charge robot-tokens (or a test fake) for a completion run."""

    def can_afford(self, tokens: int) -> bool:
        """Return True if a charge of ``tokens`` model tokens would be allowed."""

    def charge(
        self,
        tokens: int,
        *,
        reason: str = "",
        metadata: Optional[Mapping[str, object]] = None,
    ) -> ChargeReceipt:
        """Debit the cost of ``tokens`` model tokens. Raise ChargeDenied if refused."""


@dataclass
class FakeCharger:
    """An in-memory charger for tests. One robot-token per model token by default."""

    balance: int = 100
    rate: int = 1
    good: str = "completion"
    charges: list[ChargeReceipt] = field(default_factory=list)

    def can_afford(self, tokens: int) -> bool:
        if tokens < 0:
            return False
        return self._cost(tokens) <= self.balance

    def charge(
        self,
        tokens: int,
        *,
        reason: str = "",
        metadata: Optional[Mapping[str, object]] = None,
    ) -> ChargeReceipt:
        if tokens < 0:
            raise ChargeDenied("charge refused: token count must be non-negative", tokens=tokens)
        cost = self._cost(tokens)
        if cost > self.balance:
            raise ChargeDenied(
                f"charge refused: insufficient balance (cost {cost}, balance {self.balance})",
                tokens=tokens,
                code="insufficient_balance",
            )
        self.balance -= cost
        receipt = ChargeReceipt(
            amount=str(cost),
            good=self.good,
            quantity=tokens,
            balance_after=str(self.balance),
            metadata={"reason": reason, **dict(metadata or {})} if (reason or metadata) else None,
        )
        self.charges.append(receipt)
        return receipt

    def _cost(self, tokens: int) -> int:
        return tokens * self.rate
