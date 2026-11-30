"""Optional adapter for Joshua's robot-tokens wallet.

robot-tokens is an optional dependency. Install it with:

    pip install 'onepass[robot-tokens]'

or:

    pip install git+https://github.com/fitzyracing1/robot-tokens

This module imports robot-tokens only when RobotTokensCharger is constructed
or when load_wallet() is called. Importing onepass still works without it.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Optional, Union

from .charger import ChargeReceipt
from .errors import ChargeDenied, OnePassError

DEFAULT_GOOD = "completion"
DEFAULT_RATE = "1"
DEFAULT_UNIT = "token"


class RobotTokensCharger:
    """Charge a completion run against a robot-tokens ``Wallet``.

    The default good is ``completion``, priced at ``rate`` robot-tokens per
    model token (default 1). If that good is not already on the wallet's
    price list, it is added. The rate is illustrative, not a claim about
    real-world costs.
    """

    def __init__(
        self,
        wallet: Any,
        *,
        good: str = DEFAULT_GOOD,
        rate: Union[str, int] = DEFAULT_RATE,
        unit: str = DEFAULT_UNIT,
    ) -> None:
        _import_robot_tokens()
        self.wallet = wallet
        self.good = good
        self._ensure_good(rate=str(rate), unit=unit)

    def can_afford(self, tokens: int) -> bool:
        return bool(self.wallet.can_afford(self.good, tokens))

    def charge(
        self,
        tokens: int,
        *,
        reason: str = "",
        metadata: Optional[Mapping[str, object]] = None,
    ) -> ChargeReceipt:
        rt = _import_robot_tokens()
        try:
            cost = self.wallet.spend(
                self.good,
                tokens,
                reason=reason or "onepass completion",
                metadata=dict(metadata or {}),
            )
        except rt.SpendDenied as exc:
            raise ChargeDenied(str(exc), tokens=tokens, code=getattr(exc, "code", None)) from exc
        amount = rt.format_amount(cost)
        return ChargeReceipt(
            amount=amount,
            good=self.good,
            quantity=tokens,
            balance_after=rt.format_amount(self.wallet.balance),
            metadata=dict(metadata) if metadata else None,
        )

    def _ensure_good(self, *, rate: str, unit: str) -> None:
        # Do not overwrite a price the wallet already has for this good.
        if self.good not in self.wallet.prices:
            self.wallet.prices.set(
                self.good,
                rate,
                unit,
                "One-pass model tokens (prompt plus completion).",
            )


def load_wallet(path: Union[str, Path]) -> Any:
    """Load a wallet saved with ``Wallet.dumps()``."""
    rt = _import_robot_tokens()
    raw = Path(path).read_text(encoding="utf-8")
    try:
        return rt.Wallet.loads(raw)
    except ValueError as exc:
        # robot-tokens 0.1.0 treats an empty ledger list as missing
        # (`data.get("ledger") or ()`) and then rejects the result.
        # Rebuild the wallet from the remaining fields.
        if "ledger must be a list" not in str(exc):
            raise
        return _wallet_from_empty_ledger(rt, raw)


def _wallet_from_empty_ledger(rt: Any, raw: str) -> Any:
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise OnePassError("wallet JSON must be an object")
    prices_raw = data.get("prices")
    prices = rt.PriceList.from_dict(prices_raw) if isinstance(prices_raw, dict) else None
    cap_raw = data.get("cap")
    wallet = rt.Wallet(
        balance=str(data.get("balance") or "0"),
        cap=None if cap_raw is None else str(cap_raw),
        prices=prices,
        name=str(data.get("name") or "default"),
    )
    spent_raw = data.get("spent")
    if spent_raw not in (None, "", "0", 0):
        from decimal import Decimal

        wallet._spent = Decimal(str(spent_raw))
    return wallet


def save_wallet(wallet: Any, path: Union[str, Path]) -> None:
    """Write a wallet back to disk so a charge persists."""
    Path(path).write_text(wallet.dumps(), encoding="utf-8")


def _import_robot_tokens() -> Any:
    try:
        import robot_tokens
    except ImportError as exc:
        raise OnePassError(
            "robot-tokens is not installed. Install it with: pip install 'onepass[robot-tokens]'"
        ) from exc
    return robot_tokens
