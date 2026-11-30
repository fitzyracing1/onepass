"""An append-only JSONL ledger of token usage per run."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Union

PathLike = Union[str, Path]


def default_ledger_path() -> Path:
    return Path.home() / ".onepass" / "ledger.jsonl"


class Ledger:
    """Append-only JSON Lines file. Existing lines are never rewritten."""

    def __init__(self, path: PathLike) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()

    def append(self, entry: Mapping[str, Any]) -> dict[str, Any]:
        record = dict(entry)
        if "ts" not in record:
            record["ts"] = _now()
        line = json.dumps(record, separators=(",", ":"), sort_keys=True, ensure_ascii=False)
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
                handle.flush()
        return record

    def read(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        entries: list[dict[str, Any]] = []
        with self.path.open("r", encoding="utf-8") as handle:
            for raw in handle:
                line = raw.strip()
                if not line:
                    continue
                entries.append(json.loads(line))
        return entries

    def __iter__(self) -> Iterable[dict[str, Any]]:
        return iter(self.read())


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def optional_path(path: Optional[PathLike]) -> Optional[Ledger]:
    if path is None:
        return None
    return Ledger(path)
