"""모델별 명령 조립과 실행. 실행 방식 근거: docs/specs/cli-findings.md"""
from __future__ import annotations

import json
import os
import shutil
import threading
import time
from pathlib import Path
from typing import Callable, Protocol

from . import connectors
from .connectors import _write_json
from .events import Event, TurnResult, parse_agy_line, parse_claude_line
from .runner import CliSession
from .settings import Settings

TOOLS = "Read,Grep,Glob,WebSearch,WebFetch"
# agy 권한 범주: write_file, command, unsandboxed(셸), url, mcp — 쓰기와 실행 범주를 모두 막는다 (cli-findings Q6)
AGY_DENY = ["write_file(*)", "command(*)", "unsandboxed(*)", "run_command(*)", "browser(*)"]


class ModelAdapter(Protocol):
    key: str
    cwd: Path

    def run(self, message: str, role: str, session_id: str | None,
            on_event: Callable[[Event], None], stop: threading.Event) -> TurnResult: ...
    def warm(self, get_session_id: Callable[[], str | None]) -> None: ...
    def close_idle(self, seconds: float) -> None: ...
    def close(self) -> None: ...


class _Base:
    """CLI를 켜 두고 재사용한다. 설정, 폴더, 세션이 달라졌거나 프로세스가 죽었으면 다시 켠다."""
    key = ""
    exe_name = ""
    parse_line: Callable[[str], list[Event]]

    def __init__(self, cwd: Path, home: Path, settings: Callable[[], Settings], exe: str | None = None):
        self.cwd, self.home, self.settings, self._exe = Path(cwd), Path(home), settings, exe
        self.run_dir = self.home / "run"
        self._lock = threading.Lock()
        self._session: CliSession | None = None
        self._opened_for: tuple | None = None  # (설정 지문, 세션 id)
        self._last_used = 0.0
        self._closed = False

    def exe(self) -> str | None:
        return self._exe or shutil.which(self.exe_name)

    def mcp_servers(self) -> dict:
        raise NotImplementedError

    def build_cmd(self, session_id: str | None) -> list[str]:
        raise NotImplementedError

    def stdin_line(self, message: str) -> str:
        raise NotImplementedError

    def env(self) -> dict | None:
        return None

    def _fingerprint(self) -> str:
        return json.dumps([self.build_cmd(None), self.mcp_servers(), str(self.cwd)])

    def _open(self, session_id: str | None) -> CliSession:
        want = (self._fingerprint(), session_id)
        if not (self._session and self._session.alive and self._opened_for == want):
            self._drop()
            self._session = CliSession(self.build_cmd(session_id), type(self).parse_line, self.cwd, self.env())
            self._opened_for = want
        self._last_used = time.monotonic()
        return self._session

    def _drop(self) -> None:
        if self._session:
            self._session.close()
        self._session = None

    def run(self, message, role, session_id, on_event, stop):
        if not self.exe():
            return TurnResult("error", "", None, None, f"{self.exe_name} 실행 파일을 찾을 수 없음")
        with self._lock:
            try:
                session = self._open(session_id)
            except OSError as e:
                return TurnResult("error", "", None, None, f"실행 실패: {e}")
            r = session.turn(self.stdin_line(message), on_event, stop)
            if r.status == "ok":
                self._opened_for = (self._opened_for[0], r.session_id or session_id)
                self._last_used = time.monotonic()
            else:  # 답이 어디까지 처리됐는지 알 수 없으니 저장된 세션에서 새로 시작한다
                self._drop()
            return r

    def warm(self, get_session_id: Callable[[], str | None]) -> None:
        """다음 메시지를 기다리지 않게 미리 켜 둔다. 실패는 다음 run()에서 드러난다."""
        with self._lock:
            if self._closed or not self.exe():
                return
            try:
                self._open(get_session_id())
            except OSError:
                pass

    def close_idle(self, seconds: float) -> None:
        if self._lock.acquire(blocking=False):  # 답하는 중이면 건너뛴다
            try:
                if time.monotonic() - self._last_used > seconds:
                    self._drop()
            finally:
                self._lock.release()

    def close(self) -> None:
        self._closed = True
        got = self._lock.acquire(timeout=5)
        self._drop()
        if got:
            self._lock.release()


class ClaudeAdapter(_Base):
    key = "claude"
    exe_name = "claude"
    parse_line = staticmethod(parse_claude_line)

    def mcp_config_file(self) -> Path:
        return connectors.claude_mcp_config_file(self.settings().enabled.get("claude", []), self.run_dir)

    def mcp_servers(self) -> dict:
        return json.loads(self.mcp_config_file().read_text(encoding="utf-8"))["mcpServers"]

    def stdin_line(self, message: str) -> str:
        return json.dumps({"type": "user", "message": {"role": "user", "content": message}}, ensure_ascii=False) + "\n"

    def build_cmd(self, session_id: str | None) -> list[str]:
        s = self.settings()
        # -p 모드는 허락을 물을 수 없어 웹 검색·MCP를 자동 거부하므로 미리 허용한다
        allowed = ["WebSearch", "WebFetch"] + [f"mcp__{k}" for k in self.mcp_servers()]
        cmd = [self.exe() or "claude", "-p", "--input-format", "stream-json", "--output-format", "stream-json",
               "--verbose", "--include-partial-messages",
               "--settings", str(_write_json(self.run_dir / "claude-settings.json", {"disableAllHooks": True})),
               "--strict-mcp-config", "--disable-slash-commands", "--tools", TOOLS,
               "--model", s.claude_model, "--effort", s.claude_effort,
               "--mcp-config", str(self.mcp_config_file()), "--allowedTools", ",".join(allowed)]
        return cmd + (["--resume", session_id] if session_id else [])


class AgyAdapter(_Base):
    key = "gemini"
    exe_name = "agy"
    parse_line = staticmethod(parse_agy_line)

    @property
    def agy_home(self) -> Path:
        return self.home / "agy-home"

    def mcp_servers(self) -> dict:
        return connectors.agy_mcp_servers(self.settings().enabled.get("gemini", []))

    def stdin_line(self, message: str) -> str:
        return json.dumps({"event": "user", "message": {"role": "user", "content": message}}, ensure_ascii=False) + "\n"

    def env(self) -> dict:
        # 사용자의 개인 AGENTS.md·스킬·훅을 빼려고 홈 폴더를 바꾼다 (로그인은 키링이라 유지됨)
        return dict(os.environ, USERPROFILE=str(self.agy_home), HOME=str(self.agy_home))

    def build_cmd(self, session_id: str | None) -> list[str]:
        servers = self.mcp_servers()
        _write_json(self.agy_home / ".gemini" / "config" / "mcp_config.json", {"mcpServers": servers})
        perms = {"permissions": {"allow": [f"mcp({name}/*)" for name in servers], "deny": AGY_DENY}}
        cmd = [self.exe() or "agy", "--input-format", "stream-json", "--output-format", "stream-json",
               "--model", self.settings().gemini_model,
               "--settings", str(_write_json(self.run_dir / "agy-settings.json", perms))]
        return cmd + (["--conversation", session_id] if session_id else [])
