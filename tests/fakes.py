"""테스트용 가짜 모델 어댑터."""
import threading

from duet.events import Event, TurnResult


class FakeAdapter:
    def __init__(self, key, replies=None, delay=0.0):
        self.key, self.replies, self.delay = key, list(replies or []), delay
        self.calls = []

    def run(self, message, role, session_id, on_event, stop):
        self.calls.append((message, role, session_id))
        reply = self.replies.pop(0) if self.replies else TurnResult("ok", f"{self.key}-{len(self.calls)}", None, None)
        if self.delay and stop.wait(self.delay):
            return TurnResult("stopped", "부분", session_id, None)
        for ch in reply.text:
            on_event(Event("delta", text=ch))
        return reply
