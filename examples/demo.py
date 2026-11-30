"""Offline one-pass demo: one fake provider call and a token ledger."""

from pathlib import Path
from tempfile import TemporaryDirectory

from onepass import FakeCharger, FakeProvider, Ledger, complete

with TemporaryDirectory() as tmp:
    ledger_path = Path(tmp) / "demo-ledger.jsonl"
    provider = FakeProvider()
    charger = FakeCharger(balance=1000)
    result = complete(
        "Write a short greeting.",
        provider=provider,
        ledger=Ledger(ledger_path),
        max_tokens=200,
        charger=charger,
    )

    print(result.text)
    print(
        f"tokens: prompt={result.prompt_tokens}  "
        f"completion={result.completion_tokens}  "
        f"total={result.total_tokens}  ({result.token_source})"
    )
    print(f"provider calls: {provider.calls}")
    if result.charge:
        print(f"charged {result.charge.amount}; balance {result.charge.balance_after}")
    print(f"ledger entries: {len(Ledger(ledger_path).read())}")
