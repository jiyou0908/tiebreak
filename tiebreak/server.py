"""로컬 HTTP + SSE 서버 (spec 4, 10). 127.0.0.1 전용, 실행마다 새 토큰."""
from __future__ import annotations

import hmac
import json
import queue
import re
import secrets
import shutil
import subprocess
import threading
import time
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import NO_WINDOW
from .adapters import ModelAdapter
from .connectors import list_connectors
from .conversation import Conversation
from .orchestrator import Busy, Orchestrator
from .settings import LANGS, Settings

STATIC = Path(__file__).parent / "static"
STATIC_FILES = {"index.html": "text/html", "app.js": "text/javascript", "en.js": "text/javascript", "style.css": "text/css",
                "marked.umd.js": "text/javascript", "purify.min.js": "text/javascript", "PretendardVariable.woff2": "font/woff2"}
EFFORTS = ["low", "medium", "high", "xhigh"]
MAX_BODY = 1_000_000
IDLE_SECONDS = 30 * 60  # 이만큼 안 쓰면 켜 둔 CLI를 끄고, 입력칸을 누르면 다시 켠다
# 모델 출력에 섞인 태그가 외부로 요청을 보내거나 스크립트를 실행하지 못하게 한다
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
_ID = re.compile(r"^[\w-]+$")
_MODEL_NAME = re.compile(r"^[\w.:-]+$")


class App:
    def __init__(self, home: Path, cwd: Path, adapters: dict[str, ModelAdapter]):
        self.home, self.cwd, self.adapters = home, cwd, adapters
        self.subscribers: list[queue.Queue] = []
        self.live: dict[str, dict] = {}
        self.seq = 0  # 이벤트 번호: 화면이 상태를 읽은 뒤 놓친 이벤트만 적용하도록
        self.lock = threading.Lock()
        self.native = None  # 앱 창일 때 폴더 선택·저장 창 (window.Native)
        self._closing = threading.Event()
        conv = None
        for c in Conversation.list(home):  # 같은 폴더에서 하던 가장 최근 대화를 이어간다
            try:
                opened = Conversation.open(home, c["id"])
            except (OSError, ValueError, KeyError):  # 깨진 대화 폴더 하나가 실행을 막지 않도록
                continue
            if opened.cwd.resolve() == cwd.resolve():
                conv = opened
                break
        conv = conv or Conversation.create(home, cwd)
        self.orch = Orchestrator(conv, adapters, self.settings, self.publish)
        self._use(conv)
        self._models: tuple[float, list[str]] | None = None
        threading.Thread(target=self._reap_idle, daemon=True).start()

    def settings(self) -> Settings:
        return Settings.load(self.home)

    def _use(self, conv: Conversation) -> None:
        self.orch.conv = conv
        for a in self.adapters.values():  # claude --resume는 세션을 만든 폴더에서만 찾는다
            a.cwd = conv.cwd
        self.warm()

    def warm(self) -> None:
        """두 CLI를 뒤에서 미리 켠다. 이미 알맞게 켜져 있으면 아무 일도 하지 않는다."""
        for key, a in self.adapters.items():
            threading.Thread(target=a.warm, args=(lambda k=key: self.orch.conv.session_ids[k],), daemon=True).start()

    def _reap_idle(self) -> None:
        while not self._closing.wait(60):
            for a in self.adapters.values():
                a.close_idle(IDLE_SECONDS)

    def close(self) -> None:
        self._closing.set()
        self.orch.stop()
        self.orch.wait(10)
        for a in self.adapters.values():
            a.close()

    def publish(self, ev: dict) -> None:
        with self.lock:
            self.seq += 1
            ev = dict(ev, seq=self.seq)
            if ev["type"] == "start":
                self.live[ev["model"]] = {"role": ev["role"], "text": ""}
            elif ev["type"] == "delta" and ev["model"] in self.live:
                self.live[ev["model"]]["text"] += ev["text"]
            elif ev["type"] == "end":
                self.live.pop(ev["model"], None)
            subs = list(self.subscribers)
        for q in subs:
            q.put(ev)
        if ev["type"] == "busy" and not ev["value"]:  # 중지·오류로 꺼진 CLI를 다음 메시지 전에 다시 켠다
            self.warm()

    def state(self) -> dict:
        conv = self.orch.conv
        with self.lock:
            live, seq = json.loads(json.dumps(self.live)), self.seq
        return {"conversation": {"id": conv.id, "cwd": str(conv.cwd), "utterances": [asdict(u) for u in conv.utterances]},
                "busy": self.orch.busy, "native": self.native is not None, "live": live, "seq": seq, "settings": asdict(self.settings()),
                "conversations": Conversation.list(self.home)}

    def models(self) -> dict:
        if not self._models or time.monotonic() - self._models[0] > 600:
            names = []
            exe = shutil.which("agy")
            if exe:
                try:
                    out = subprocess.run([exe, "models"], capture_output=True, text=True, encoding="utf-8",
                                         errors="replace", timeout=60, creationflags=NO_WINDOW).stdout
                    names = [l.split("\t")[0] for l in out.splitlines() if "\t" in l]
                except (OSError, subprocess.TimeoutExpired):
                    pass
            self._models = (time.monotonic(), names)
        return {"claude": ["opus", "sonnet"], "efforts": EFFORTS, "gemini": self._models[1]}


def _valid_settings(body: dict) -> bool:
    checks = {"claude_model": lambda v: isinstance(v, str) and _MODEL_NAME.match(v),
              "gemini_model": lambda v: isinstance(v, str) and _MODEL_NAME.match(v),
              "claude_effort": lambda v: v in EFFORTS,
              "brief": lambda v: isinstance(v, bool),
              "lang": lambda v: v in LANGS,
              "enabled": lambda v: isinstance(v, dict) and set(v) <= {"claude", "gemini"}
              and all(isinstance(x, list) and all(isinstance(n, str) for n in x) for x in v.values())}
    return isinstance(body, dict) and bool(body) and all(k in checks and checks[k](v) for k, v in body.items())


def make_server(home: Path, cwd: Path, adapters: dict[str, ModelAdapter], port: int = 0) -> tuple[ThreadingHTTPServer, str]:
    app = App(Path(home), Path(cwd), adapters)
    token = secrets.token_urlsafe(24)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, code: int, body=b"", ctype="application/json; charset=utf-8", extra=None):
            if not isinstance(body, bytes):
                body = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _authorized(self, url) -> bool:
            origin = self.headers.get("Origin")
            if origin and origin != f"http://127.0.0.1:{self.server.server_address[1]}":
                return False
            given = self.headers.get("X-Tiebreak-Token") or parse_qs(url.query).get("t", [""])[0]
            return hmac.compare_digest(given.encode(), token.encode())

        def _json_body(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                return None
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return None
            return body if isinstance(body, dict) else None

        def do_GET(self):
            url = urlparse(self.path)
            if url.path in ("/", "/index.html") and not (STATIC / "index.html").is_file():
                return self._send(404, {"error": "not found"}, extra={"Content-Security-Policy": CSP})
            if url.path in ("/", "/index.html"):
                return self._static("index.html")
            if url.path.startswith("/static/"):
                return self._static(url.path[len("/static/"):])
            if not url.path.startswith("/api/") or not self._authorized(url):
                return self._send(403 if url.path.startswith("/api/") else 404, {"error": "forbidden"})
            if url.path == "/api/events":
                return self._events()
            if url.path == "/api/state":
                return self._send(200, app.state())
            if url.path == "/api/connectors":
                model = parse_qs(url.query).get("model", [""])[0]
                if model not in ("claude", "gemini"):
                    return self._send(400, {"error": "model"})
                on = set(app.settings().enabled.get(model, []))
                return self._send(200, [dict(asdict(c), enabled=c.name in on) for c in list_connectors(model)])
            if url.path == "/api/models":
                return self._send(200, app.models())
            if url.path == "/api/export":
                conv = app.orch.conv
                return self._send(200, conv.export_markdown(app.settings().lang).encode("utf-8"), "text/markdown; charset=utf-8",
                                  {"Content-Disposition": f'attachment; filename="tiebreak-{conv.id}.md"'})
            return self._send(404, {"error": "not found"})

        def do_POST(self):
            url = urlparse(self.path)
            body = self._json_body()  # 거절할 때도 먼저 읽는다: 안 읽고 끊으면 Windows에서 응답 대신 연결 오류가 난다
            if not self._authorized(url):
                return self._send(403, {"error": "forbidden"})
            if body is None:
                return self._send(400, {"error": "bad json"})
            try:
                if url.path == "/api/send":
                    text = body.get("text")
                    if not isinstance(text, str) or not text.strip():
                        return self._send(400, {"error": "빈 메시지"})
                    app.orch.send(text, body.get("mode"), body.get("answerer"))
                    return self._send(202, {"ok": True})
                if url.path == "/api/rebut":
                    app.orch.rebut()
                    return self._send(202, {"ok": True})
                if url.path == "/api/stop":
                    app.orch.stop()
                    return self._send(202, {"ok": True})
                if url.path == "/api/warm":
                    app.warm()
                    return self._send(202, {"ok": True})
                if url.path in ("/api/pick-folder", "/api/export") and app.native is None:
                    return self._send(400, {"error": "앱 창에서만 됩니다"})
                if url.path == "/api/pick-folder":
                    return self._send(200, {"folder": app.native.pick_folder(str(app.orch.conv.cwd))})
                if url.path == "/api/export":
                    conv = app.orch.conv
                    return self._send(200, {"saved": app.native.save_text(f"tiebreak-{conv.id}.md", conv.export_markdown(app.settings().lang))})
                if url.path == "/api/new":
                    if app.orch.busy:
                        raise Busy()
                    folder = Path(body.get("cwd") or app.orch.conv.cwd)
                    if not folder.is_dir():
                        return self._send(400, {"error": f"폴더가 없습니다: {folder}"})
                    app._use(Conversation.create(app.home, folder))
                    return self._send(200, app.state())
                if url.path == "/api/open":
                    conv_id = body.get("id")
                    if not isinstance(conv_id, str) or not _ID.match(conv_id) or \
                            not (app.home / "conversations" / conv_id / "meta.json").exists():
                        return self._send(400, {"error": "없는 대화"})
                    if app.orch.busy:
                        raise Busy()
                    try:
                        conv = Conversation.open(app.home, conv_id)
                    except (OSError, ValueError, KeyError):
                        return self._send(400, {"error": "열 수 없는 대화"})
                    app._use(conv)
                    return self._send(200, app.state())
                if url.path == "/api/settings":
                    if not _valid_settings(body):
                        return self._send(400, {"error": "잘못된 설정"})
                    s = app.settings()
                    for k, v in body.items():
                        setattr(s, k, v)
                    s.save(app.home)
                    app.warm()
                    return self._send(200, asdict(s))
            except Busy:
                return self._send(409, {"error": "진행 중"})
            except (ValueError, TypeError, OSError) as e:
                return self._send(400, {"error": str(e)})
            return self._send(404, {"error": "not found"})

        def _static(self, name: str):
            path = STATIC / name
            if name not in STATIC_FILES or not path.is_file():
                return self._send(404, {"error": "not found"})
            data = path.read_bytes()
            if name == "index.html":  # 처음부터 고른 언어로 그리게 한다
                data = data.replace(b'<html lang="ko">', f'<html lang="{app.settings().lang}">'.encode())
            self._send(200, data, STATIC_FILES[name] + "; charset=utf-8", {"Content-Security-Policy": CSP})

        def _events(self):
            q: queue.Queue = queue.Queue()
            with app.lock:
                app.subscribers.append(q)
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(b": connected\n\n")
                self.wfile.flush()
                while True:
                    try:
                        ev = q.get(timeout=15)
                        chunk = f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
                    except queue.Empty:
                        chunk = ": ping\n\n"
                    self.wfile.write(chunk.encode("utf-8"))
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                pass
            finally:
                with app.lock:
                    app.subscribers.remove(q)

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    server.app = app  # __main__에서 종료 시 진행 중 턴을 멈추려고 노출
    return server, token
