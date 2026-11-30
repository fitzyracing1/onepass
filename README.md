# onepass

Onepass is a one-pass AI wrapper. It reads your request once and writes the whole answer in a single model call. There are no tool loops, no self-checking rounds, and no multi-step agent passes.

Each run meters tokens as part of the work: prompt, completion, and total counts go into an append-only JSONL ledger. You can set an up-front token budget, and you can optionally charge the run through Joshua's [robot-tokens](https://github.com/fitzyracing1/robot-tokens) wallet.

## What you gain

- Speed: one round trip to the model
- Cost: you do not pay for extra planning or retry calls
- An exact token count for the run, when the provider reports usage

## What you lose

- No fact-checking
- No tools (no web search, no code execution)
- No mid-answer self-correction

If the first draft is wrong, you start a new run.

"One pass" means **one model call**. The library records that call, then stops.

## Install

```bash
pip install git+https://github.com/fitzyracing1/onepass
# or from a checkout:
pip install -e ".[dev]"
```

Python 3.9+, no required dependencies. A live model is optional: tests and demos use a deterministic offline fake provider, so CI needs no secrets.

To charge runs with robot-tokens:

```bash
pip install 'onepass[robot-tokens]'
# or:
pip install git+https://github.com/fitzyracing1/robot-tokens
```

## Usage

```bash
# Offline demo (no network, no API key)
onepass --provider fake "Summarize this in one sentence."

# Live OpenAI-compatible endpoint
export ONEPASS_API_KEY=...          # or OPENAI_API_KEY
export ONEPASS_MODEL=gpt-4o-mini    # optional
export ONEPASS_BASE_URL=https://api.openai.com/v1
onepass "Summarize this in one sentence."
```

The same OpenAI-compatible client works with other hosts that speak that API (for example a local server). Point `ONEPASS_BASE_URL` at the host. The API key is read from the environment only. It is never printed and never written to the ledger.

```bash
# Cap the run at 200 tokens total. If the prompt alone is over the cap,
# onepass refuses and does not call the model.
onepass --provider fake --max-tokens 200 "Write a short greeting."

# Show the token ledger
onepass ledger
onepass ledger --json
```

Python:

```python
from onepass import FakeProvider, Ledger, complete

result = complete(
    "Write a short greeting.",
    provider=FakeProvider(),
    ledger=Ledger("onepass-ledger.jsonl"),
    max_tokens=200,
)
print(result.text)
print(result.total_tokens, result.token_source)  # "provider" or "estimated"
```

Token counts come from the provider's `usage` field when it is present. If the provider omits usage, onepass falls back to a character-based estimate (about four characters per token) and labels it **estimated**.

The default ledger path is `~/.onepass/ledger.jsonl`. Override it with `--ledger` or `ONEPASS_LEDGER`. Entries are append-only. The ledger stores token counts, a prompt hash, and charge metadata. It does not store the prompt text or any secret.

## Token budget

`--max-tokens` (or `ONEPASS_MAX_TOKENS`) is an up-front budget for **prompt plus completion**. Before the model is called, onepass estimates the prompt. If that estimate is already over the budget, the run is refused and no provider call is made. Otherwise the remaining budget is passed to the provider as a completion cap.

Because the prompt has not been sent yet, the pre-check uses the same labeled estimate, not the provider's later usage count.

## robot-tokens hook

[robot-tokens](https://github.com/fitzyracing1/robot-tokens) is a token wallet and price list for robots. The hook is optional: onepass works without it.

When a wallet is provided, onepass:

1. If a `--max-tokens` budget is set, checks that the wallet can afford that many model tokens **before** calling the model. If not, the run is refused.
2. After the single model call, charges the wallet for the **actual** total tokens used.
3. If a charge fails after the call (for example when no budget was set and the wallet cannot cover the completion), the answer is still returned and the miss is recorded on the result and in the ledger.

The default good is `completion`, priced at 1 robot-token per model token. That rate is illustrative. You can change the good or the rate when you construct `RobotTokensCharger`.

```python
from robot_tokens import Wallet
from onepass import FakeProvider, complete
from onepass.robot import RobotTokensCharger

wallet = Wallet(balance=500, cap=200, name="onepass")
charger = RobotTokensCharger(wallet)  # adds a "completion" price if missing
result = complete(
    "Write a short greeting.",
    provider=FakeProvider(),
    max_tokens=200,
    charger=charger,
)
print(result.charge.amount, wallet.balance)
```

From the CLI, pass a wallet saved with `Wallet.dumps()`:

```bash
onepass --provider fake --wallet ./wallet.json --max-tokens 200 "Hello"
```

`ONEPASS_WALLET` works too. After a successful charge the wallet file is written back.

## License

MIT. Copyright (c) 2026 Joshua Almeida
