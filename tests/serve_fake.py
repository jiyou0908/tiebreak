"""화면 확인용: 가짜 모델로 서버를 띄운다.  python tests/serve_fake.py [포트] [지난 대화 턴 수]"""
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent))
from fakes import FakeAdapter  # noqa: E402

from tiebreak.conversation import Conversation  # noqa: E402
from tiebreak.events import Event, TurnResult  # noqa: E402
from tiebreak.server import make_server  # noqa: E402

REPLY = """**두께의 제곱에 비례합니다.** 두 배로 하면 네 배가 됩니다.

| 두께 | 시간상수 |
|---|---|
| 1배 | 1배 |
| 2배 | 4배 |

관계식은 `τ = L² / D`이고, 자세한 내용은 [문서](https://example.com)에 있습니다.
위험한 태그: <img src=x onerror=alert(1)> <script>alert(1)</script> <button id="send">가짜 버튼</button>

- 확산계수가 일정하다는 가정이 있습니다
- 확인 못 한 것: 표면 거칠기
"""


class Slow(FakeAdapter):
    def run(self, message, role, session_id, on_event, stop):
        if "오류" in message.split("[이번 차례]")[0][-40:]:
            return TurnResult("error", "", None, None, "시험용 오류")
        time.sleep(1.5)
        on_event(Event("tool", text="search_papers"))
        for i in range(0, len(REPLY), 4):
            if stop.wait(0.02):
                return TurnResult("stopped", REPLY[:i], session_id, None)
            on_event(Event("delta", text=REPLY[i:i + 4]))
        return TurnResult("ok", REPLY, f"{self.key}-S", {"input_tokens": 1200, "output_tokens": 80})


home = Path(tempfile.mkdtemp(prefix="tiebreak-fake-"))
turns = int(sys.argv[2]) if len(sys.argv) > 2 else 0
if turns:
    c = Conversation.create(home, home)
    for i in range(turns):
        c.add("user", "prompt", f"{i + 1}번째 질문: 두께를 바꾸면 시간상수는 어떻게 돼?")
        c.add("claude", "answer", REPLY * 4)
        c.add("gemini", "review", REPLY * 3)
server, token = make_server(home, home, {"claude": Slow("claude"), "gemini": Slow("gemini")},
                            port=int(sys.argv[1]) if len(sys.argv) > 1 else 0)
print(f"http://127.0.0.1:{server.server_address[1]}/?t={token}", flush=True)
server.serve_forever()
