"""단일/동시/반론 턴 진행 (spec 6.2–6.4)."""
from __future__ import annotations

import threading
from typing import Callable

from .adapters import ModelAdapter
from .conversation import Conversation
from .events import Event, TurnResult
from .prompts import OTHER, instruction, intro
from .settings import Settings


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
        body, ids = conv.compose(model, instruction(model, role, self.settings().brief))
        if conv.session_ids[model] is None:
            body = f"{intro(model)}\n\n{body}"
        self.publish({"type": "start", "model": model, "role": role})

        def on_event(ev: Event):
            if ev.kind == "delta":
                self.publish({"type": "delta", "model": model, "text": ev.text})
            elif ev.kind == "tool":
                self.publish({"type": "tool", "model": model, "name": ev.text})
            elif ev.kind == "rate_limit":
                self.publish({"type": "rate_limit", "model": model, "data": ev.data})

        try:
            r = self.adapters[model].run(body, role, conv.session_ids[model], on_event, self._stop)
        except Exception as e:  # 어댑터 버그가 턴 전체와 busy 상태를 망가뜨리지 않도록
            r = TurnResult("error", "", None, None, f"{type(e).__name__}: {e}")
        if r.status == "ok":
            if r.session_id:
                conv.set_session(model, r.session_id)
            conv.mark_delivered(model, ids)
        u = conv.add(model, role, r.text, r.status, r.usage)
        self.publish({"type": "end", "model": model, "role": role, "id": u.id, "status": r.status,
                      "text": r.text, "usage": r.usage, "error": r.error})
        return r
