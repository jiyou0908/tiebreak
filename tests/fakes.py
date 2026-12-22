"""테스트용 가짜 모델 어댑터."""
import threading

from tiebreak.events import Event, TurnResult


class FakeAdapter:
    def __init__(self, key, replies=None, delay=0.0):
        self.key, self.replies, self.delay = key, list(replies or []), delay
        self.calls = []
        self.warmed = 0
        self.closed = False

    def warm(self, get_session_id):
        get_session_id()
        self.warmed += 1

    def close_idle(self, seconds):
        pass

    def close(self):
        self.closed = True

    def run(self, message, role, session_id, on_event, stop):
        self.calls.append((message, role, session_id))
        reply = self.replies.pop(0) if self.replies else TurnResult("ok", f"{self.key}-{len(self.calls)}", None, None)
        if self.delay and stop.wait(self.delay):
            return TurnResult("stopped", "부분", session_id, None)
        for ch in reply.text:
            on_event(Event("delta", text=ch))
        return reply
