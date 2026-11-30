"""Command line interface for onepass."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Optional, Sequence

from .complete import RunResult, complete
from .errors import BudgetExceeded, ChargeDenied, OnePassError, ProviderError
from .ledger import Ledger, default_ledger_path
from .providers import FakeProvider, OpenAICompatibleProvider, Provider

_KNOWN = {"complete", "ledger", "help"}


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in {"-h", "--help", "help"}:
        _print_help()
        return 0
    if args[0] == "ledger":
        return _cmd_ledger(args[1:])
    if args[0] == "complete":
        return _cmd_complete(args[1:])
    return _cmd_complete(args)


def _print_help() -> None:
    sys.stdout.write(
        """onepass — one model call, with a token meter

Usage:
  onepass [options] PROMPT
  onepass complete [options] PROMPT
  onepass ledger [--path PATH] [--json]

Options:
  --provider {fake,openai}   Model provider (default: ONEPASS_PROVIDER or openai)
  --model NAME               Model name (ONEPASS_MODEL)
  --base-url URL             OpenAI-compatible API base URL (ONEPASS_BASE_URL)
  --max-tokens N             Up-front budget for prompt plus completion
  --ledger PATH              Append-only JSONL ledger (ONEPASS_LEDGER)
  --no-ledger                Do not write a ledger entry
  --wallet PATH              robot-tokens wallet JSON (ONEPASS_WALLET)
  -h, --help                 Show this help

Environment:
  ONEPASS_PROVIDER, ONEPASS_MODEL, ONEPASS_BASE_URL, ONEPASS_LEDGER,
  ONEPASS_MAX_TOKENS, ONEPASS_WALLET
  ONEPASS_API_KEY or OPENAI_API_KEY  (never printed)

The API key is read from the environment only. It is never written to the
ledger or printed in errors.
"""
    )


def _cmd_complete(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(prog="onepass", add_help=False)
    parser.add_argument("--provider", choices=("fake", "openai"), default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument("--base-url", dest="base_url", default=None)
    parser.add_argument("--max-tokens", dest="max_tokens", type=int, default=None)
    parser.add_argument("--ledger", default=None)
    parser.add_argument("--no-ledger", action="store_true")
    parser.add_argument("--wallet", default=None)
    parser.add_argument("-h", "--help", action="store_true")
    parser.add_argument("prompt", nargs=argparse.REMAINDER)
    try:
        opts = parser.parse_args(list(argv))
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 1
    if opts.help:
        _print_help()
        return 0
    prompt = " ".join(opts.prompt).strip()
    if not prompt:
        sys.stderr.write("onepass: missing prompt\n")
        _print_help()
        return 2

    provider_name = (opts.provider or os.environ.get("ONEPASS_PROVIDER") or "openai").strip()
    try:
        provider = _make_provider(provider_name, model=opts.model, base_url=opts.base_url)
    except OnePassError as exc:
        sys.stderr.write(f"onepass: {exc}\n")
        return 1

    ledger = None if opts.no_ledger else Ledger(_ledger_path(opts.ledger))
    max_tokens = opts.max_tokens
    if max_tokens is None:
        raw = os.environ.get("ONEPASS_MAX_TOKENS")
        if raw:
            try:
                max_tokens = int(raw)
            except ValueError:
                sys.stderr.write("onepass: ONEPASS_MAX_TOKENS must be an integer\n")
                return 2

    charger = None
    wallet_path = opts.wallet or os.environ.get("ONEPASS_WALLET")
    if wallet_path:
        try:
            charger = _make_charger(wallet_path)
        except OnePassError as exc:
            sys.stderr.write(f"onepass: {exc}\n")
            return 1

    try:
        result = complete(
            prompt,
            provider=provider,
            ledger=ledger,
            max_tokens=max_tokens,
            charger=charger,
        )
    except BudgetExceeded as exc:
        sys.stderr.write(f"onepass: {exc}\n")
        return 2
    except ChargeDenied as exc:
        sys.stderr.write(f"onepass: {exc}\n")
        return 2
    except (ProviderError, OnePassError, ValueError) as exc:
        sys.stderr.write(f"onepass: {exc}\n")
        return 1

    if wallet_path and charger is not None:
        _save_wallet_quietly(charger, wallet_path)

    _print_result(result)
    return 0


def _cmd_ledger(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(prog="onepass ledger", add_help=False)
    parser.add_argument("--path", default=None)
    parser.add_argument("--json", dest="as_json", action="store_true")
    parser.add_argument("-h", "--help", action="store_true")
    try:
        opts = parser.parse_args(list(argv))
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 1
    if opts.help:
        _print_help()
        return 0
    path = Path(opts.path) if opts.path else _ledger_path(None)
    ledger = Ledger(path)
    entries = ledger.read()
    if opts.as_json:
        sys.stdout.write(json.dumps(entries, indent=2, ensure_ascii=False) + "\n")
        return 0
    if not entries:
        sys.stdout.write(f"no ledger entries at {path}\n")
        return 0
    sys.stdout.write(f"{'id':<20} {'status':<10} {'total':>8} {'source':<12} {'model':<20} ts\n")
    for entry in entries:
        sys.stdout.write(
            f"{str(entry.get('id', '')):<20} "
            f"{str(entry.get('status', '')):<10} "
            f"{str(entry.get('total_tokens', '')):>8} "
            f"{str(entry.get('token_source', '')):<12} "
            f"{str(entry.get('model', '')):<20} "
            f"{entry.get('ts', '')}\n"
        )
    return 0


def _make_provider(name: str, *, model: Optional[str], base_url: Optional[str]) -> Provider:
    if name == "fake":
        return FakeProvider(model=model or os.environ.get("ONEPASS_MODEL") or "fake-onepass")
    if name != "openai":
        raise ProviderError(f"unknown provider {name!r} (use fake or openai)")
    key = os.environ.get("ONEPASS_API_KEY") or os.environ.get("OPENAI_API_KEY") or ""
    chosen_model = model or os.environ.get("ONEPASS_MODEL") or "gpt-4o-mini"
    url = base_url or os.environ.get("ONEPASS_BASE_URL") or "https://api.openai.com/v1"
    return OpenAICompatibleProvider(base_url=url, api_key=key, model=chosen_model)


def _ledger_path(override: Optional[str]) -> Path:
    if override:
        return Path(override)
    env = os.environ.get("ONEPASS_LEDGER")
    if env:
        return Path(env)
    return default_ledger_path()


def _make_charger(wallet_path: str):
    from .robot import RobotTokensCharger, load_wallet

    wallet = load_wallet(wallet_path)
    return RobotTokensCharger(wallet)


def _save_wallet_quietly(charger, wallet_path: str) -> None:
    try:
        from .robot import save_wallet

        wallet = getattr(charger, "wallet", None)
        if wallet is not None:
            save_wallet(wallet, wallet_path)
    except Exception as exc:
        sys.stderr.write(f"onepass: warning: could not save wallet: {exc}\n")


def _print_result(result: RunResult) -> None:
    sys.stdout.write(result.text)
    if result.text and not result.text.endswith("\n"):
        sys.stdout.write("\n")
    sys.stdout.write(
        f"\ntokens: prompt={result.prompt_tokens}  "
        f"completion={result.completion_tokens}  "
        f"total={result.total_tokens}  ({result.usage_label()})\n"
    )
    if result.charge is not None:
        sys.stdout.write(
            f"charged: {result.charge.amount} robot-tokens "
            f"for {result.charge.quantity} model tokens"
        )
        if result.charge.balance_after is not None:
            sys.stdout.write(f"  (balance {result.charge.balance_after})")
        sys.stdout.write("\n")
    if result.charge_error:
        sys.stdout.write(f"charge skipped: {result.charge_error}\n")
