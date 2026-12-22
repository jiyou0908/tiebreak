from __future__ import annotations

import copy
import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

LANGS = ("ko", "en")
DEFAULT_ENABLED = {"claude": ["plugin:research-desk:reference-lookup-hosted"], "gemini": ["semantic-scholar"]}


@dataclass
class Settings:
    claude_model: str = "opus"
    claude_effort: str = "medium"
    gemini_model: str = "gemini-4-neon-medium"
    brief: bool = True
    lang: str = "ko"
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
        s = cls(**{k: v for k, v in raw.items() if k in known})
        if s.lang not in LANGS:
            s.lang = "ko"
        return s

    def save(self, home: Path) -> None:
        tmp = home / "settings.json.tmp"
        tmp.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, home / "settings.json")


def app_home() -> Path:
    home, old = Path.home() / ".tiebreak", Path.home() / ".duet"
    if os.environ.get("TIEBREAK_HOME"):
        home = Path(os.environ["TIEBREAK_HOME"])
    elif old.is_dir() and not home.exists():  # 아직 못 옮겼으면 옮길 때까지 예전 폴더를 계속 쓴다
        home = old
    home.mkdir(parents=True, exist_ok=True)
    return home


def move_old_home() -> None:
    """예전 이름(duet)의 저장 폴더를 통째로 옮긴다. 새 폴더가 이미 있으면 건드리지 않는다."""
    home, old = Path.home() / ".tiebreak", Path.home() / ".duet"
    if old.is_dir() and not home.exists():
        try:
            old.rename(home)
        except OSError:  # 예전 앱이 켜져 있는 등: 이번에는 예전 폴더로 실행하고 다음에 다시 시도한다
            pass
