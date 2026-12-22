"""단일/동시/반론 턴 진행 (spec 6.2–6.4)."""
from __future__ import annotations

import re
import threading
from typing import Callable

from .adapters import ModelAdapter
from .conversation import Conversation
from .events import Event, TurnResult
from .prompts import OTHER, WORDS, instruction, intro
from .settings import Settings


_LOST_SESSION = re.compile(r"no conversation|not found|does not exist|찾을 수 없", re.I)


class Busy(Exception):
    pass


class Orchestrator:
    def __init__(self, conv: Conversation, adapters: dict[str, ModelAdapter],
                 settings: Callable[[], Settings], publish: Callable[[dict], None]):
        self.conv, self.adapters, self.settings, self.publish = conv, adapters, settings, publish
        self.busy = False
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def send(self, text: str, mode: str, answerer: str | None) -> None:
        if mode not in ("single", "both") or (mode == "single" and answerer not in self.adapters):
            raise ValueError(f"잘못된 모드: {mode}/{answerer}")

        def work():
            u = self.conv.add("user", "prompt", text)
            self.publish({"type": "user", "id": u.id, "text": text})
            if mode == "both":
                self._parallel("answer")
            elif self._call(answerer, "answer").status == "ok" and not self._stop.is_set():
                self._call(OTHER[answerer], "review")

        self._start(work)

    def rebut(self) -> None:
        self._start(lambda: self._parallel("rebut"))

    def stop(self) -> None:
        self._stop.set()

    def wait(self, timeout: float | None = None) -> None:
        if self._thread:
            self._thread.join(timeout)

    def _start(self, work: Callable[[], None]) -> None:
        with self._lock:
            if self.busy:
                raise Busy()
            self.busy = True
            self._stop = threading.Event()
        self.publish({"type": "busy", "value": True})

        def run():
            try:
                work()
            finally:
                self.busy = False
                self.publish({"type": "busy", "value": False})

        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()

    def _parallel(self, role: str) -> None:
        ts = [threading.Thread(target=self._call, args=(m, role)) for m in self.adapters]
        for t in ts:
            t.start()
        for t in ts:
            t.join()

    def _call(self, model: str, role: str) -> TurnResult:
        conv = self.conv
        s = self.settings()
        instr = instruction(model, role, s.brief, s.lang)
        body, ids = conv.compose(model, instr, s.lang)
        if conv.session_ids[model] is None:
            body = f"{intro(model, s.lang)}\n\n{body}"
        self.publish({"type": "start", "model": model, "role": role})

        def on_event(ev: Event):
            if ev.kind == "delta":
                self.publish({"type": "delta", "model": model, "text": ev.text})
            elif ev.kind == "tool":
                self.publish({"type": "tool", "model": model, "name": ev.text})
            elif ev.kind == "rate_limit":
                self.publish({"type": "rate_limit", "model": model, "data": ev.data})

        r = self._run(model, body, role, conv.session_ids[model], on_event)
        if r.status == "error" and conv.session_ids[model] and _LOST_SESSION.search(r.error):
            # CLI가 오래된 세션을 지웠으면 새 세션으로 전체 대화를 한 번 다시 보낸다
            w = WORDS[s.lang]
            body = f"{intro(model, s.lang)}\n\n{w['history']}\n{conv.full_history(s.lang)}\n\n{w['turn']}\n{instr}"
            r = self._run(model, body, role, None, on_event)
        u = None
        try:
            u = conv.add(model, role, r.text, r.status, r.usage)  # 답을 먼저 저장해야 아래 저장이 실패해도 남는다
            if r.status == "ok":
                if r.session_id:
                    conv.set_session(model, r.session_id)
                conv.mark_delivered(model, ids)
        except OSError as e:
            r.error = r.error or f"저장 실패: {e}"
        finally:
            self.publish({"type": "end", "model": model, "role": role, "id": u.id if u else None,
                          "status": r.status, "text": r.text, "usage": r.usage, "error": r.error})
        return r

    def _run(self, model, body, role, session_id, on_event) -> TurnResult:
        try:
            return self.adapters[model].run(body, role, session_id, on_event, self._stop)
        except Exception as e:  # 어댑터 버그가 턴 전체와 busy 상태를 망가뜨리지 않도록
            return TurnResult("error", "", None, None, f"{type(e).__name__}: {e}")
