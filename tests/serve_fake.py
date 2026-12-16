"""화면 확인용: 가짜 모델로 서버를 띄운다.  python tests/serve_fake.py"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent))
from fakes import FakeAdapter  # noqa: E402

from duet.events import TurnResult  # noqa: E402
from duet.server import make_server  # noqa: E402

REPLY = """## 요약
| 항목 | 값 |
|---|---|
| 표본 | 30명 |

**굵게**, `코드`, 그리고 위험한 태그: <img src=x onerror=alert(1)> <script>alert(1)</script>

- 확인 못 한 것: 효과 크기"""


class Slow(FakeAdapter):
    def run(self, message, role, session_id, on_event, stop):
        self.replies = [TurnResult("ok", REPLY, f"{self.key}-S", {"input_tokens": 1200, "output_tokens": 80})]
        return super().run(message, role, session_id, on_event, stop)


home = Path(tempfile.mkdtemp(prefix="duet-fake-"))
server, token = make_server(home, home, {"claude": Slow("claude", delay=3), "gemini": Slow("gemini", delay=3)},
                            port=int(sys.argv[1]) if len(sys.argv) > 1 else 0)
print(f"http://127.0.0.1:{server.server_address[1]}/?t={token}", flush=True)
server.serve_forever()
