import json

from onepass.cli import main


def test_cli_fake_complete_and_ledger(tmp_path, capsys, monkeypatch):
    ledger = tmp_path / "ledger.jsonl"
    monkeypatch.delenv("ONEPASS_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    code = main(["--provider", "fake", "--ledger", str(ledger), "Hello from the CLI"])
    assert code == 0
    out = capsys.readouterr().out
    assert "onepass: Hello from the CLI" in out
    assert "total=" in out
    assert "(provider)" in out
    assert "sk-" not in out

    code = main(["ledger", "--path", str(ledger)])
    assert code == 0
    listed = capsys.readouterr().out
    assert "ok" in listed
    assert "fake-onepass" in listed

    code = main(["ledger", "--path", str(ledger), "--json"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert len(payload) == 1
    assert payload[0]["status"] == "ok"
    assert "Hello from the CLI" not in json.dumps(payload)


def test_cli_budget_refusal(tmp_path, capsys):
    ledger = tmp_path / "ledger.jsonl"
    prompt = "Y" * 80
    code = main(["--provider", "fake", "--ledger", str(ledger), "--max-tokens", "2", prompt])
    assert code == 2
    err = capsys.readouterr().err
    assert "exceeds the token budget" in err
    entries = json.loads((tmp_path / "ledger.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert entries["status"] == "refused"


def test_cli_help():
    assert main(["--help"]) == 0


def test_cli_missing_prompt(capsys):
    assert main(["--provider", "fake"]) == 2
    assert "missing prompt" in capsys.readouterr().err


def test_cli_does_not_print_env_secrets(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("ONEPASS_API_KEY", "sk-should-never-appear")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-also-secret")
    code = main(["--provider", "fake", "--no-ledger", "Hello"])
    assert code == 0
    captured = capsys.readouterr()
    assert "sk-should-never-appear" not in captured.out
    assert "sk-should-never-appear" not in captured.err
    assert "sk-also-secret" not in captured.out
    assert "sk-also-secret" not in captured.err


def test_cli_openai_without_key_fails_cleanly(monkeypatch, capsys):
    monkeypatch.delenv("ONEPASS_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ONEPASS_PROVIDER", raising=False)
    code = main(["--no-ledger", "Hello"])
    assert code == 1
    err = capsys.readouterr().err
    assert "API key is not set" in err
    assert "ONEPASS_API_KEY" in err or "OPENAI_API_KEY" in err
