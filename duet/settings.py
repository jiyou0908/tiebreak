from __future__ import annotations

import copy
import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

DEFAULT_ENABLED = {"claude": ["plugin:research-desk:reference-lookup-hosted"], "gemini": ["semantic-scholar"]}


@dataclass
class Settings:
    claude_model: str = "opus"
    claude_effort: str = "medium"
    gemini_model: str = "gemini-4-neon-medium"
    brief: bool = True
    enabled: dict[str, list[str]] = field(default_factory=lambda: copy.deepcopy(DEFAULT_ENABLED))

    @classmethod
    def load(cls, home: Path) -> "Settings":
        try:
            raw = json.loads((home / "settings.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        if not isinstance(raw, dict):
            return cls()
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in raw.items() if k in known})

    def save(self, home: Path) -> None:
        tmp = home / "settings.json.tmp"
        tmp.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, home / "settings.json")


def duet_home() -> Path:
    home = Path(os.environ.get("DUET_HOME") or Path.home() / ".duet")
    home.mkdir(parents=True, exist_ok=True)
    return home
