from onepass import FakeProvider, Ledger, complete


def test_ledger_appends_one_line_per_run(tmp_path):
    path = tmp_path / "ledger.jsonl"
    ledger = Ledger(path)
    provider = FakeProvider()
    first = complete("alpha", provider=provider, ledger=ledger)
    second = complete("beta", provider=provider, ledger=ledger)
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    entries = ledger.read()
    assert [entry["id"] for entry in entries] == [first.run_id, second.run_id]
    assert entries[0]["status"] == "ok"
    assert entries[0]["prompt_tokens"] == first.prompt_tokens
    assert entries[0]["completion_tokens"] == first.completion_tokens
    assert entries[0]["total_tokens"] == first.total_tokens
    assert entries[0]["token_source"] == "provider"
    assert "prompt_sha256" in entries[0]
    assert "alpha" not in path.read_text(encoding="utf-8")
    assert first.run_id != second.run_id


def test_ledger_is_append_only(tmp_path):
    path = tmp_path / "nested" / "ledger.jsonl"
    ledger = Ledger(path)
    complete("first", provider=FakeProvider(), ledger=ledger)
    original = path.read_text(encoding="utf-8")
    complete("second", provider=FakeProvider(), ledger=ledger)
    updated = path.read_text(encoding="utf-8")
    assert updated.startswith(original)
    assert original in updated
    assert len(updated.splitlines()) == 2


def test_missing_ledger_reads_as_empty(tmp_path):
    assert Ledger(tmp_path / "missing.jsonl").read() == []


def test_ledger_does_not_store_secrets(tmp_path):
    path = tmp_path / "ledger.jsonl"
    complete("please use sk-secret-example", provider=FakeProvider(), ledger=Ledger(path))
    text = path.read_text(encoding="utf-8")
    assert "sk-secret-example" not in text
    assert "Authorization" not in text
