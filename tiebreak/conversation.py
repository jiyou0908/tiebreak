"""공유 대화 기록과 모델별 '아직 못 본 발언' 대기열 (spec 6.1, 9)."""
from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from .prompts import NAMES, OTHER, ROLES, WORDS

MODELS = ("claude", "gemini")


@dataclass
class Utterance:
    id: int
    speaker: str  # "user" | "claude" | "gemini"
    role: str  # "prompt" | "answer" | "review" | "rebut"
    text: str
    status: str = "ok"  # "ok" | "stopped" | "error"
    usage: dict | None = None
    ts: str = ""


def _tag(u: Utterance, lang: str) -> str:
    return WORDS[lang]["user"] if u.speaker == "user" else f"{NAMES[u.speaker]} {ROLES[lang][u.role]}"


class Conversation:
    def __init__(self, home: Path, conv_id: str, cwd: Path):
        self.id, self.cwd = conv_id, Path(cwd)
        self.dir = Path(home) / "conversations" / conv_id
        self.utterances: list[Utterance] = []
        self.session_ids: dict[str, str | None] = {m: None for m in MODELS}
        self.pending: dict[str, list[int]] = {m: [] for m in MODELS}
        self._lock = threading.RLock()

    @classmethod
    def create(cls, home: Path, cwd: Path) -> "Conversation":
        root = Path(home) / "conversations"
        root.mkdir(parents=True, exist_ok=True)
        base = time.strftime("%Y%m%d-%H%M%S")
        conv_id, n = base, 1
        while (root / conv_id).exists():
            n += 1
            conv_id = f"{base}-{n}"
        c = cls(home, conv_id, cwd)
        c.dir.mkdir()
        (c.dir / "transcript.jsonl").touch()
        c._save_meta()
        return c

    @classmethod
    def open(cls, home: Path, conv_id: str) -> "Conversation":
        d = Path(home) / "conversations" / conv_id
        meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        c = cls(home, conv_id, Path(meta["cwd"]))
        c.session_ids.update(meta.get("session_ids", {}))
        c.pending.update(meta.get("pending", {}))
        path = d / "transcript.jsonl"
        raw = path.read_text(encoding="utf-8")
        if raw and not raw.endswith("\n"):  # 강제 종료로 반쯤 쓰인 줄을 잘라 다음 기록이 붙지 않게 한다
            raw = raw[: raw.rfind("\n") + 1]
            path.write_text(raw, encoding="utf-8")
        for line in raw.splitlines():
            try:
                c.utterances.append(Utterance(**json.loads(line)))
            except (ValueError, TypeError):  # 강제 종료로 마지막 줄이 깨진 경우
                continue
        return c

    @staticmethod
    def list(home: Path) -> list[dict]:
        out = []
        for d in (Path(home) / "conversations").glob("*/"):
            t = d / "transcript.jsonl"
            if not t.exists():
                continue
            title = ""
            for line in t.read_text(encoding="utf-8").splitlines():
                try:
                    u = json.loads(line)
                except ValueError:
                    continue
                if u.get("speaker") == "user":
                    title = u["text"][:40]
                    break
            out.append({"id": d.name, "title": title or "(빈 대화)", "updated": t.stat().st_mtime})
        return sorted(out, key=lambda x: x["updated"], reverse=True)

    def _save_meta(self) -> None:
        tmp = self.dir / "meta.json.tmp"
        tmp.write_text(json.dumps({"cwd": str(self.cwd), "session_ids": self.session_ids, "pending": self.pending},
                                  ensure_ascii=False), encoding="utf-8")
        for attempt in range(5):  # Windows에서 백신 등이 파일을 잠깐 잡고 있으면 실패한다
            try:
                os.replace(tmp, self.dir / "meta.json")
                return
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.1 * (attempt + 1))

    def add(self, speaker: str, role: str, text: str, status: str = "ok", usage: dict | None = None) -> Utterance:
        with self._lock:
            u = Utterance(len(self.utterances) + 1, speaker, role, text, status, usage,
                          time.strftime("%Y-%m-%dT%H:%M:%S"))
            self.utterances.append(u)
            with open(self.dir / "transcript.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(asdict(u), ensure_ascii=False) + "\n")
            if status == "ok":
                for m in (MODELS if speaker == "user" else (OTHER[speaker],)):
                    self.pending[m].append(u.id)
            self._save_meta()
            return u

    def compose(self, model: str, instruction: str, lang: str = "ko") -> tuple[str, list[int]]:
        with self._lock:
            ids = list(self.pending[model])
            by_id = {u.id: u for u in self.utterances}
            blocks = [f"<{_tag(by_id[i], lang)}>\n{by_id[i].text}\n</{_tag(by_id[i], lang)}>" for i in ids if i in by_id]
        w = WORDS[lang]
        head = w["unseen"] + "\n" + "\n".join(blocks) + "\n\n" if blocks else ""
        return f"{head}{w['turn']}\n{instruction}", ids

    def full_history(self, lang: str = "ko") -> str:
        # shortcut: 최근 10만 자만 보냄, 대화가 아주 길어지면 요약으로 교체
        with self._lock:
            blocks = [f"<{_tag(u, lang)}>\n{u.text}\n</{_tag(u, lang)}>" for u in self.utterances if u.status == "ok"]
        return "\n".join(blocks)[-100_000:]

    def mark_delivered(self, model: str, ids: list[int]) -> None:
        with self._lock:
            done = set(ids)
            self.pending[model] = [i for i in self.pending[model] if i not in done]
            self._save_meta()

    def set_session(self, model: str, session_id: str) -> None:
        with self._lock:
            self.session_ids[model] = session_id
            self._save_meta()

    def export_markdown(self, lang: str = "ko") -> str:
        w = WORDS[lang]
        parts = [f"# {w['title']} {self.id}\n"]
        for u in self.utterances:
            head = w["user"] if u.speaker == "user" else f"{NAMES[u.speaker]} ({ROLES[lang][u.role]})"
            note = w.get(u.status, "")
            parts.append(f"## {head}{note}\n\n{u.text}\n")
        return "\n".join(parts)
