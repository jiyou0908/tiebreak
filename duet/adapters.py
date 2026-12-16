"""모델별 명령 조립과 실행. 실행 방식 근거: docs/specs/cli-findings.md"""
from __future__ import annotations

import json
import os
import shutil
import threading
from pathlib import Path
from typing import Callable, Protocol

from .events import Event, TurnResult, parse_agy_line, parse_claude_line
from .runner import run_process
from .settings import Settings

ANSWER_TOOLS = "Read,Grep,Glob,WebSearch,WebFetch"
READ_TOOLS = "Read,Grep,Glob"
AGY_DENY = ["write_file(*)", "run_command(*)", "command(*)", "browser(*)"]


class ModelAdapter(Protocol):
    key: str

    def run(self, message: str, role: str, session_id: str | None,
            on_event: Callable[[Event], None], stop: threading.Event) -> TurnResult: ...


def _write_json(path: Path, obj) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    return path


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
        # shortcut: 커넥터 없음, Task 6에서 connectors.claude_mcp_config_file로 교체
        return _write_json(self.run_dir / "claude-mcp.json", {"mcpServers": {}})

    def build_cmd(self, role: str, session_id: str | None) -> list[str]:
        s = self.settings()
        cmd = [self.exe() or "claude", "-p", "--output-format", "stream-json", "--verbose",
               "--include-partial-messages",
               "--settings", str(_write_json(self.run_dir / "claude-settings.json", {"disableAllHooks": True})),
               "--strict-mcp-config", "--disable-slash-commands",
               "--tools", ANSWER_TOOLS if role == "answer" else READ_TOOLS,
               "--model", s.claude_model, "--effort", s.claude_effort]
        if role == "answer":
            cmd += ["--mcp-config", str(self.mcp_config_file())]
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
        # shortcut: 커넥터 없음, Task 6에서 사용자의 mcp_config.json에서 켠 것만 복사하도록 교체
        return {}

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
