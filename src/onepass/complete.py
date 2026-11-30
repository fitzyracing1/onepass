"""The one-pass completion: exactly one provider call per run."""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from typing import Any, Optional

from .charger import Charger, ChargeReceipt
from .errors import BudgetExceeded, ChargeDenied
from .estimate import estimate_tokens
from .ledger import Ledger
from .providers import Completion, Provider


@dataclass(frozen=True)
class RunResult:
    """The answer and the token meter for a single one-pass run."""

    text: str
    model: str
    provider: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    token_source: str
    budget: Optional[int]
    run_id: str
    charge: Optional[ChargeReceipt] = None
    charge_error: Optional[str] = None

    def usage_label(self) -> str:
        return "provider" if self.token_source == "provider" else "estimated"


def complete(
    prompt: str,
    *,
    provider: Provider,
    ledger: Optional[Ledger] = None,
    max_tokens: Optional[int] = None,
    charger: Optional[Charger] = None,
) -> RunResult:
    """Read ``prompt`` once and write the whole answer in a single model call.

    There is no tool loop, no self-check, and no second provider call.
    ``max_tokens``, if set, is an up-front budget for prompt plus completion.
    If the estimated prompt alone exceeds that budget, the run is refused and
    the provider is not called.
    """
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("prompt must be a non-empty string")
    if max_tokens is not None and max_tokens <= 0:
        raise ValueError("max_tokens must be a positive integer")

    run_id = _new_run_id()
    prompt_tokens = estimate_tokens(prompt)
    completion_cap = _budget_cap_or_refuse(
        prompt=prompt,
        prompt_tokens=prompt_tokens,
        max_tokens=max_tokens,
        provider=provider,
        ledger=ledger,
        run_id=run_id,
        charger=charger,
    )

    completion = provider.complete(prompt, max_tokens=completion_cap)
    result = _result_from_completion(
        completion,
        provider_name=provider.name,
        budget=max_tokens,
        run_id=run_id,
    )
    result = _charge_after_run(result, charger=charger)
    _record(ledger, result, prompt=prompt, status="ok", reason=None)
    return result


def _budget_cap_or_refuse(
    *,
    prompt: str,
    prompt_tokens: int,
    max_tokens: Optional[int],
    provider: Provider,
    ledger: Optional[Ledger],
    run_id: str,
    charger: Optional[Charger],
) -> Optional[int]:
    if max_tokens is not None and prompt_tokens > max_tokens:
        _record_refusal(
            ledger,
            prompt=prompt,
            prompt_tokens=prompt_tokens,
            budget=max_tokens,
            provider=provider,
            run_id=run_id,
            reason="budget_exceeded",
        )
        raise BudgetExceeded(
            f"prompt alone exceeds the token budget "
            f"(estimated prompt tokens {prompt_tokens}, budget {max_tokens})",
            prompt_tokens=prompt_tokens,
            budget=max_tokens,
        )
    if charger is not None and max_tokens is not None and not charger.can_afford(max_tokens):
        _record_refusal(
            ledger,
            prompt=prompt,
            prompt_tokens=prompt_tokens,
            budget=max_tokens,
            provider=provider,
            run_id=run_id,
            reason="charge_denied",
        )
        raise ChargeDenied(
            f"charger refused the run: cannot afford a budget of {max_tokens} tokens",
            tokens=max_tokens,
            code="cannot_afford_budget",
        )
    if max_tokens is None:
        return None
    return max_tokens - prompt_tokens


def _charge_after_run(result: RunResult, *, charger: Optional[Charger]) -> RunResult:
    if charger is None:
        return result
    try:
        receipt = charger.charge(
            result.total_tokens,
            reason="onepass completion",
            metadata={"run_id": result.run_id, "model": result.model},
        )
    except ChargeDenied as exc:
        # The model call already happened. Keep the answer and record the miss.
        return _with_charge(result, charge=None, charge_error=str(exc))
    return _with_charge(result, charge=receipt, charge_error=None)


def _with_charge(
    result: RunResult,
    *,
    charge: Optional[ChargeReceipt],
    charge_error: Optional[str],
) -> RunResult:
    return RunResult(
        text=result.text,
        model=result.model,
        provider=result.provider,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        total_tokens=result.total_tokens,
        token_source=result.token_source,
        budget=result.budget,
        run_id=result.run_id,
        charge=charge,
        charge_error=charge_error,
    )


def _result_from_completion(
    completion: Completion,
    *,
    provider_name: str,
    budget: Optional[int],
    run_id: str,
) -> RunResult:
    usage = completion.usage
    return RunResult(
        text=completion.text,
        model=completion.model,
        provider=provider_name,
        prompt_tokens=usage.prompt_tokens,
        completion_tokens=usage.completion_tokens,
        total_tokens=usage.total_tokens,
        token_source=usage.source,
        budget=budget,
        run_id=run_id,
    )


def _record(
    ledger: Optional[Ledger],
    result: RunResult,
    *,
    prompt: str,
    status: str,
    reason: Optional[str],
) -> None:
    if ledger is None:
        return
    entry: dict[str, Any] = {
        "id": result.run_id,
        "status": status,
        "reason": reason,
        "provider": result.provider,
        "model": result.model,
        "prompt_tokens": result.prompt_tokens,
        "completion_tokens": result.completion_tokens,
        "total_tokens": result.total_tokens,
        "token_source": result.token_source,
        "budget": result.budget,
        "prompt_chars": len(prompt),
        "prompt_sha256": _prompt_hash(prompt),
        "charge": result.charge.to_dict() if result.charge is not None else None,
        "charge_error": result.charge_error,
    }
    ledger.append(entry)


def _record_refusal(
    ledger: Optional[Ledger],
    *,
    prompt: str,
    prompt_tokens: int,
    budget: int,
    provider: Provider,
    run_id: str,
    reason: str,
) -> None:
    if ledger is None:
        return
    ledger.append(
        {
            "id": run_id,
            "status": "refused",
            "reason": reason,
            "provider": provider.name,
            "model": provider.model,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": 0,
            "total_tokens": prompt_tokens,
            "token_source": "estimated",
            "budget": budget,
            "prompt_chars": len(prompt),
            "prompt_sha256": _prompt_hash(prompt),
            "charge": None,
            "charge_error": None,
        }
    )


def _prompt_hash(prompt: str) -> str:
    return hashlib.sha256(prompt.encode("utf-8")).hexdigest()


def _new_run_id() -> str:
    return "op_" + secrets.token_hex(8)
