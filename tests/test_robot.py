import pytest

from onepass import ChargeDenied, FakeProvider, complete

robot_tokens = pytest.importorskip("robot_tokens")

from onepass.robot import RobotTokensCharger, load_wallet, save_wallet  # noqa: E402


def test_robot_tokens_charger_spends_from_wallet():
    wallet = robot_tokens.Wallet(balance=1000, cap=500, name="test")
    charger = RobotTokensCharger(wallet, rate="1")
    provider = FakeProvider()
    result = complete("Hello", provider=provider, max_tokens=100, charger=charger)
    assert provider.calls == 1
    assert result.charge is not None
    assert result.charge.good == "completion"
    assert result.charge.quantity == result.total_tokens
    assert float(result.charge.amount) == float(result.total_tokens)
    assert float(wallet.balance) == 1000 - result.total_tokens
    assert any(entry.kind == "spend" and entry.good == "completion" for entry in wallet.ledger)


def test_robot_tokens_cannot_afford_budget_skips_the_model():
    wallet = robot_tokens.Wallet(balance=3, name="tight")
    charger = RobotTokensCharger(wallet)
    provider = FakeProvider()
    with pytest.raises(ChargeDenied):
        complete("Hello", provider=provider, max_tokens=50, charger=charger)
    assert provider.calls == 0
    assert float(wallet.balance) == 3


def test_wallet_round_trip(tmp_path):
    path = tmp_path / "wallet.json"
    wallet = robot_tokens.Wallet(balance=250, cap=100, name="disk")
    save_wallet(wallet, path)
    loaded = load_wallet(path)
    charger = RobotTokensCharger(loaded)
    result = complete("Hi", provider=FakeProvider(), max_tokens=80, charger=charger)
    assert result.charge is not None
    save_wallet(loaded, path)
    again = load_wallet(path)
    assert float(again.balance) == float(loaded.balance)
