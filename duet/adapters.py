"""모델별 명령 조립과 실행. 실행 방식 근거: docs/specs/cli-findings.md"""
from __future__ import annotations

import json
import os
import shutil
import threading
from pathlib import Path
from typing import Callable, Protocol

from . import connectors
from .connectors import _write_json
from .events import Event, TurnResult, parse_agy_line, parse_claude_line
from .runner import run_process
from .settings import Settings

ANSWER_TOOLS = "Read,Grep,Glob,WebSearch,WebFetch"
READ_TOOLS = "Read,Grep,Glob"
# agy 권한 범주: write_file, command, unsandboxed(셸), url, mcp — 쓰기와 실행 범주를 모두 막는다 (cli-findings Q6)
AGY_DENY = ["write_file(*)", "command(*)", "unsandboxed(*)", "run_command(*)", "browser(*)"]


class ModelAdapter(Protocol):
    key: str

    def run(self, message: str, role: str, session_id: str | None,
            on_event: Callable[[Event], None], stop: threading.Event) -> TurnResult: ...


class _Base:
    key = ""
    exe_name = ""

    def __init__(self, cwd: Path, home: Path, settings: Callable[[], Settings], exe: str | None = None):
        self.cwd, self.home, self.settings, self._exe = Path(cwd), Path(home), settings, exe
        self.run_dir = self.home / "run"

    def exe(self) -> str | None:
        return self._exe or shutil.which(self.exe_name)


class ClaudeAdapter(_Base):
    key = "claude"
    exe_name = "claude"

    def mcp_config_file(self) -> Path:
        return connectors.claude_mcp_config_file(self.settings().enabled.get("claude", []), self.run_dir)

    def build_cmd(self, role: str, session_id: str | None) -> list[str]:
        s = self.settings()
        cmd = [self.exe() or "claude", "-p", "--output-format", "stream-json", "--verbose",
               "--include-partial-messages",
               "--settings", str(_write_json(self.run_dir / "claude-settings.json", {"disableAllHooks": True})),
               "--strict-mcp-config", "--disable-slash-commands",
               "--tools", ANSWER_TOOLS if role == "answer" else READ_TOOLS,
               "--model", s.claude_model, "--effort", s.claude_effort]
        if role == "answer":
            mcp = self.mcp_config_file()
            servers = json.loads(mcp.read_text(encoding="utf-8"))["mcpServers"]
            # -p 모드는 허락을 물을 수 없어 웹 검색·MCP를 자동 거부하므로 미리 허용한다
            allowed = ["WebSearch", "WebFetch"] + [f"mcp__{k}" for k in servers]
            cmd += ["--mcp-config", str(mcp), "--allowedTools", ",".join(allowed)]
        if session_id:
            cmd += ["--resume", session_id]
        return cmd

    def run(self, message, role, session_id, on_event, stop):
        if not self.exe():
            return TurnResult("error", "", None, None, "claude 실행 파일을 찾을 수 없음")
        return run_process(self.build_cmd(role, session_id), message, parse_claude_line, on_event, self.cwd, stop)


class AgyAdapter(_Base):
    key = "gemini"
    exe_name = "agy"

    @property
    def agy_home(self) -> Path:
        return self.home / "agy-home"

    def mcp_servers(self, role: str) -> dict:
        # 켠 커넥터는 답변 역할에만 붙인다 (spec 7.5)
        return connectors.agy_mcp_servers(self.settings().enabled.get("gemini", [])) if role == "answer" else {}

    @staticmethod
    def stdin_line(message: str) -> str:
        return json.dumps({"event": "user", "message": {"role": "user", "content": message}}, ensure_ascii=False) + "\n"

    def build_cmd(self, role: str, session_id: str | None) -> list[str]:
        servers = self.mcp_servers(role)
        _write_json(self.agy_home / ".gemini" / "config" / "mcp_config.json", {"mcpServers": servers})
        perms = {"permissions": {"allow": [f"mcp({name}/*)" for name in servers], "deny": AGY_DENY}}
        cmd = [self.exe() or "agy", "--input-format", "stream-json", "--output-format", "stream-json",
               "--model", self.settings().gemini_model,
               "--settings", str(_write_json(self.run_dir / f"agy-settings-{role}.json", perms))]
        if session_id:
            cmd += ["--conversation", session_id]
        return cmd

    def run(self, message, role, session_id, on_event, stop):
        if not self.exe():
            return TurnResult("error", "", None, None, "agy 실행 파일을 찾을 수 없음")
        # 사용자의 개인 AGENTS.md·스킬·훅을 빼려고 홈 폴더를 바꾼다 (로그인은 키링이라 유지됨)
        env = dict(os.environ, USERPROFILE=str(self.agy_home), HOME=str(self.agy_home))
        return run_process(self.build_cmd(role, session_id), self.stdin_line(message), parse_agy_line,
                           on_event, self.cwd, stop, env=env)
