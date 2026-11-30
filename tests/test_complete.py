import pytest

from onepass import BudgetExceeded, FakeProvider, Ledger, complete
from onepass.estimate import estimate_tokens


def test_single_provider_call_per_run():
    provider = FakeProvider()
    result = complete("Hello there", provider=provider)
    assert provider.calls == 1
    assert provider.prompts == ["Hello there"]
    assert result.text == "onepass: Hello there"
    assert result.provider == "fake"
    assert result.token_source == "provider"
    assert result.total_tokens == result.prompt_tokens + result.completion_tokens
    assert result.run_id.startswith("op_")


def test_two_runs_are_two_calls():
    provider = FakeProvider()
    complete("one", provider=provider)
    complete("two", provider=provider)
    assert provider.calls == 2
    assert provider.prompts == ["one", "two"]


def test_empty_prompt_is_rejected_without_a_call():
    provider = FakeProvider()
    with pytest.raises(ValueError, match="non-empty"):
        complete("   ", provider=provider)
    assert provider.calls == 0


def test_budget_refusal_makes_no_provider_call(tmp_path):
    provider = FakeProvider()
    ledger = Ledger(tmp_path / "ledger.jsonl")
    prompt = "X" * 80  # estimate is 20 tokens
    assert estimate_tokens(prompt) == 20
    with pytest.raises(BudgetExceeded) as exc:
        complete(prompt, provider=provider, ledger=ledger, max_tokens=5)
    assert provider.calls == 0
    assert exc.value.prompt_tokens == 20
    assert exc.value.budget == 5
    entries = ledger.read()
    assert len(entries) == 1
    assert entries[0]["status"] == "refused"
    assert entries[0]["reason"] == "budget_exceeded"
    assert entries[0]["prompt_tokens"] == 20
    assert entries[0]["budget"] == 5


def test_budget_passes_remaining_tokens_to_provider():
    provider = FakeProvider()
    prompt = "Hello"
    prompt_tokens = estimate_tokens(prompt)
    budget = prompt_tokens + 3
    result = complete(prompt, provider=provider, max_tokens=budget)
    assert provider.calls == 1
    assert provider.last_max_tokens == 3
    assert result.budget == budget
    assert result.completion_tokens <= 3


def test_prompt_equal_to_budget_allows_zero_completion_cap():
    provider = FakeProvider()
    prompt = "abcd"  # exactly 1 estimated token
    result = complete(prompt, provider=provider, max_tokens=1)
    assert provider.calls == 1
    assert provider.last_max_tokens == 0
    assert result.completion_tokens == 0
    assert result.text == ""


def test_invalid_budget_is_rejected_without_a_call():
    provider = FakeProvider()
    with pytest.raises(ValueError, match="positive"):
        complete("Hello", provider=provider, max_tokens=0)
    assert provider.calls == 0
