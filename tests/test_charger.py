import pytest

from onepass import ChargeDenied, FakeCharger, FakeProvider, Ledger, complete


def test_fake_charger_is_billed_for_actual_tokens():
    provider = FakeProvider()
    charger = FakeCharger(balance=1000)
    result = complete("Hello", provider=provider, charger=charger)
    assert provider.calls == 1
    assert result.charge is not None
    assert result.charge.quantity == result.total_tokens
    assert result.charge.amount == str(result.total_tokens)
    assert len(charger.charges) == 1
    assert charger.balance == 1000 - result.total_tokens
    assert result.charge_error is None


def test_budget_charge_refusal_makes_no_provider_call(tmp_path):
    provider = FakeProvider()
    charger = FakeCharger(balance=2)
    ledger = Ledger(tmp_path / "ledger.jsonl")
    with pytest.raises(ChargeDenied) as exc:
        complete("Hello", provider=provider, ledger=ledger, max_tokens=50, charger=charger)
    assert provider.calls == 0
    assert charger.charges == []
    assert exc.value.code == "cannot_afford_budget"
    entries = ledger.read()
    assert len(entries) == 1
    assert entries[0]["status"] == "refused"
    assert entries[0]["reason"] == "charge_denied"


def test_charge_failure_after_call_still_returns_the_answer():
    provider = FakeProvider()
    charger = FakeCharger(balance=0)
    # No max_tokens budget, so there is no up-front affordability check.
    result = complete("Hello", provider=provider, charger=charger)
    assert provider.calls == 1
    assert result.text.startswith("onepass:")
    assert result.charge is None
    assert result.charge_error is not None
    assert "insufficient balance" in result.charge_error


def test_affordable_budget_charges_after_the_single_call():
    provider = FakeProvider()
    charger = FakeCharger(balance=500)
    result = complete("Hi", provider=provider, max_tokens=100, charger=charger)
    assert provider.calls == 1
    assert result.charge is not None
    assert charger.balance == 500 - result.total_tokens
