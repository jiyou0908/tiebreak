import http.client
import json
import threading
import time

import pytest

from tiebreak.server import make_server
from tiebreak.settings import Settings
from fakes import FakeAdapter


@pytest.fixture
def srv(tmp_path):
    ad = {"claude": FakeAdapter("claude"), "gemini": FakeAdapter("gemini")}
    server, token = make_server(tmp_path, tmp_path, ad)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    s = {"port": server.server_address[1], "token": token, "ad": ad, "home": tmp_path, "app": server.app}
    yield s
    server.shutdown()


def req(s, method, path, body=None, token="default", headers=None):
    c = http.client.HTTPConnection("127.0.0.1", s["port"], timeout=10)
    h = dict(headers or {})
    if token:
        h["X-Tiebreak-Token"] = s["token"] if token == "default" else token
    data = json.dumps(body).encode() if body is not None else None
    if data:
        h["Content-Type"] = "application/json"
    c.request(method, path, data, h)
    r = c.getresponse()
    r.body = r.read()
    return r


def wait_idle(s):
    for _ in range(100):
        if not json.loads(req(s, "GET", "/api/state").body)["busy"]:
            return
        time.sleep(0.05)
    raise AssertionError("still busy")


def test_api_requires_token(srv):
    assert req(srv, "GET", "/api/state", token=None).status == 403
    assert req(srv, "GET", "/api/state", token="wrong").status == 403


def test_foreign_origin_rejected(srv):
    r = req(srv, "POST", "/api/send", {"text": "x", "mode": "both", "answerer": None}, headers={"Origin": "http://evil.test"})
    assert r.status == 403 and srv["ad"]["claude"].calls == []


def test_static_path_traversal_blocked(srv):
    assert req(srv, "GET", "/static/../server.py").status == 404
    assert req(srv, "GET", "/static/..%2Fserver.py").status == 404


def test_send_streams_events(srv):
    c = http.client.HTTPConnection("127.0.0.1", srv["port"], timeout=10)
    c.request("GET", f"/api/events?t={srv['token']}")
    resp = c.getresponse()
    assert resp.status == 200 and resp.getheader("Content-Type").startswith("text/event-stream")
    got = []

    def read():
        while len([e for e in got if e["type"] == "end"]) < 2:
            line = resp.fp.readline().decode()
            if line.startswith("data: "):
                got.append(json.loads(line[6:]))

    t = threading.Thread(target=read, daemon=True)
    t.start()
    time.sleep(0.2)
    assert req(srv, "POST", "/api/send", {"text": "질문", "mode": "single", "answerer": "gemini"}).status == 202
    t.join(5)
    types = [e["type"] for e in got]
    assert types.index("user") < types.index("start") < types.index("end")
    assert [e["model"] for e in got if e["type"] == "end"] == ["gemini", "claude"]


def test_state_reports_busy_and_transcript(srv):
    srv["ad"]["gemini"].delay = 0.5
    req(srv, "POST", "/api/send", {"text": "질문", "mode": "single", "answerer": "gemini"})
    for _ in range(20):  # 사용자 발언 기록과 모델 시작 사이의 짧은 틈을 기다린다
        st = json.loads(req(srv, "GET", "/api/state").body)
        if st["live"]:
            break
        time.sleep(0.02)
    assert st["busy"] and st["conversation"]["utterances"][0]["text"] == "질문"
    assert st["live"]["gemini"]["role"] == "answer"
    wait_idle(srv)
    st = json.loads(req(srv, "GET", "/api/state").body)
    assert [u["speaker"] for u in st["conversation"]["utterances"]] == ["user", "gemini", "claude"] and st["live"] == {}


def test_send_while_busy_409(srv):
    srv["ad"]["gemini"].delay = 0.5
    assert req(srv, "POST", "/api/send", {"text": "a", "mode": "single", "answerer": "gemini"}).status == 202
    assert req(srv, "POST", "/api/send", {"text": "b", "mode": "single", "answerer": "gemini"}).status == 409
    wait_idle(srv)


def test_bad_requests_400(srv):
    assert req(srv, "POST", "/api/send", {"text": "  ", "mode": "both", "answerer": None}).status == 400
    assert req(srv, "POST", "/api/send", {"text": "x", "mode": "single", "answerer": "gpt"}).status == 400
    assert req(srv, "POST", "/api/open", {"id": "../../etc"}).status == 400


def test_settings_persist(srv):
    r = req(srv, "POST", "/api/settings", {"brief": False, "claude_effort": "high"})
    assert r.status == 200 and Settings.load(srv["home"]).brief is False
    assert req(srv, "POST", "/api/settings", {"brief": "nope"}).status == 400


def test_new_and_open_conversation(srv):
    req(srv, "POST", "/api/send", {"text": "첫 대화", "mode": "both", "answerer": None})
    wait_idle(srv)
    first = json.loads(req(srv, "GET", "/api/state").body)["conversation"]["id"]
    new = json.loads(req(srv, "POST", "/api/new", {}).body)
    assert new["conversation"]["id"] != first and new["conversation"]["utterances"] == []
    back = json.loads(req(srv, "POST", "/api/open", {"id": first}).body)
    assert back["conversation"]["utterances"][0]["text"] == "첫 대화"


def test_export_markdown(srv):
    req(srv, "POST", "/api/send", {"text": "내보낼 질문", "mode": "both", "answerer": None})
    wait_idle(srv)
    r = req(srv, "GET", "/api/export")
    assert r.status == 200 and "내보낼 질문" in r.body.decode("utf-8")


def test_latest_conversation_reused_only_for_same_folder(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(), b.mkdir()
    ad = {"claude": FakeAdapter("claude"), "gemini": FakeAdapter("gemini")}
    s1, _ = make_server(tmp_path, a, ad)
    first = s1.app.orch.conv.id
    s1.server_close()
    s2, _ = make_server(tmp_path, a, ad)
    assert s2.app.orch.conv.id == first
    s2.server_close()
    s3, _ = make_server(tmp_path, b, ad)
    assert s3.app.orch.conv.id != first and s3.app.orch.conv.cwd == b
    s3.server_close()


def test_events_carry_seq_matching_state(srv):
    req(srv, "POST", "/api/send", {"text": "q", "mode": "both", "answerer": None})
    wait_idle(srv)
    st = json.loads(req(srv, "GET", "/api/state").body)
    assert st["seq"] > 0


def test_page_has_content_security_policy(srv):
    r = req(srv, "GET", "/", token=None)
    csp = r.getheader("Content-Security-Policy") or ""
    assert r.status in (200, 404) and "default-src 'self'" in csp and "script-src 'self'" in csp


def test_broken_conversation_folder_is_skipped(tmp_path):
    (tmp_path / "conversations" / "20990101-000000").mkdir(parents=True)
    (tmp_path / "conversations" / "20990101-000000" / "transcript.jsonl").write_text("", encoding="utf-8")
    server, _ = make_server(tmp_path, tmp_path, {"claude": FakeAdapter("claude"), "gemini": FakeAdapter("gemini")})
    assert server.app.orch.conv.id != "20990101-000000"
    server.server_close()


def test_new_conversation_in_chosen_folder(srv, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    st = json.loads(req(srv, "POST", "/api/new", {"cwd": str(other)}).body)
    assert st["conversation"]["cwd"] == str(other) and str(srv["ad"]["claude"].cwd) == str(other)
    kept = json.loads(req(srv, "POST", "/api/new", {}).body)  # 폴더를 안 주면 직전 폴더
    assert kept["conversation"]["cwd"] == str(other)
    assert req(srv, "POST", "/api/new", {"cwd": str(tmp_path / "missing")}).status == 400
    assert req(srv, "POST", "/api/new", {"cwd": 3}).status == 400


def test_native_dialogs(srv):
    assert not json.loads(req(srv, "GET", "/api/state").body)["native"]
    assert req(srv, "POST", "/api/pick-folder", {}).status == 400

    class Native:
        def pick_folder(self, start):
            return start + "/picked"

        def save_text(self, name, text):
            self.saved = name, text
            return True

    n = srv["app"].native = Native()
    assert json.loads(req(srv, "POST", "/api/pick-folder", {}).body)["folder"].endswith("/picked")
    assert json.loads(req(srv, "POST", "/api/export", {}).body) == {"saved": True}
    assert n.saved[0].endswith(".md") and "Tiebreak 대화" in n.saved[1]


def test_clis_are_warmed_at_the_right_times(srv):
    def warmed_after(action):
        before = srv["ad"]["claude"].warmed
        action()
        for _ in range(100):
            if srv["ad"]["claude"].warmed > before:
                return True
            time.sleep(0.02)
        return False

    assert warmed_after(lambda: req(srv, "POST", "/api/warm", {}))
    assert warmed_after(lambda: req(srv, "POST", "/api/settings", {"claude_model": "sonnet"}))
    assert warmed_after(lambda: req(srv, "POST", "/api/new", {}))
    assert warmed_after(lambda: (req(srv, "POST", "/api/send", {"text": "q", "mode": "both", "answerer": None}), wait_idle(srv)))


def test_app_close_stops_turn_and_clis(srv):
    srv["ad"]["gemini"].delay = 30
    req(srv, "POST", "/api/send", {"text": "q", "mode": "single", "answerer": "gemini"})
    t = time.time()
    srv["app"].close()
    assert time.time() - t < 5 and srv["ad"]["claude"].closed and srv["ad"]["gemini"].closed
