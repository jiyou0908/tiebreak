"""CLI 프로세스 하나를 켜 두고, 한 줄씩 보내 여러 턴을 주고받는다."""
from __future__ import annotations

import os
import queue
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable

from . import NO_WINDOW
from .events import Event, TurnResult


def _kill_tree(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if os.name == "nt":  # .cmd 래퍼와 MCP 서버 같은 자식까지 끝낸다
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, creationflags=NO_WINDOW)
    else:
        proc.kill()


class CliSession:
    def __init__(self, cmd: list[str], parse_line: Callable[[str], list[Event]], cwd: Path, env: dict | None = None):
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     text=True, encoding="utf-8", errors="replace", cwd=cwd, env=env,
                                     creationflags=NO_WINDOW)
        self._events: queue.Queue[Event | None] = queue.Queue()  # None = 출력이 끝남
        self._stderr: deque[str] = deque(maxlen=50)
        threading.Thread(target=self._read, args=(parse_line,), daemon=True).start()
        self._err_thread = threading.Thread(target=lambda: self._stderr.extend(self.proc.stderr), daemon=True)
        self._err_thread.start()

    def _read(self, parse_line) -> None:
        try:
            for line in self.proc.stdout:
                for ev in parse_line(line):
                    self._events.put(ev)
        finally:
            self._events.put(None)

    @property
    def alive(self) -> bool:
        return self.proc.poll() is None

    def close(self) -> None:
        _kill_tree(self.proc)

    def _write(self, line: str) -> None:
        try:
            self.proc.stdin.write(line)
            self.proc.stdin.flush()
        except (OSError, ValueError):  # 프로세스가 먼저 끝난 경우: 출력 끝(None)으로 드러난다
            pass

    def turn(self, line: str, on_event: Callable[[Event], None], stop: threading.Event,
             timeout: float = 1800) -> TurnResult:
        # 긴 글은 CLI가 읽을 때까지 쓰기가 막히므로, 그동안에도 중지할 수 있게 따로 쓴다
        threading.Thread(target=self._write, args=(line,), daemon=True).start()
        deadline = time.monotonic() + timeout
        session_id, deltas = None, []
        while True:
            if stop.is_set():
                self.close()
                return TurnResult("stopped", "".join(deltas), session_id, None)
            if time.monotonic() > deadline:
                self.close()
                return TurnResult("error", "".join(deltas), session_id, None, f"timeout ({timeout:.0f}s)")
            try:
                ev = self._events.get(timeout=0.1)
            except queue.Empty:
                continue
            if ev is None:
                code = self.proc.wait()
                self._err_thread.join(timeout=5)
                msg = "".join(self._stderr).strip()[-500:] or f"exit {code}, 최종 응답 없음"
                return TurnResult("error", "".join(deltas), session_id, None, msg)
            session_id = ev.session_id or session_id
            if ev.kind == "delta":
                deltas.append(ev.text)
            elif ev.kind == "tool" and deltas and not deltas[-1].endswith("\n\n"):
                deltas.append("\n\n")  # 도구 호출 앞뒤 글을 구분
            on_event(ev)
            if ev.kind == "error":
                return TurnResult("error", "".join(deltas), session_id, None, ev.text or "알 수 없는 오류")
            if ev.kind == "final":
                # Claude의 result는 마지막 메시지만 담으므로, 도구 호출 전에 쓴 글까지 흘러온 글 전체를 쓴다
                return TurnResult("ok", "".join(deltas).strip() or ev.text, session_id, ev.usage)
