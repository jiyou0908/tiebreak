"""CLI 하나를 실행해 stream-json 출력을 Event로 흘리고 TurnResult를 돌려준다."""
from __future__ import annotations

import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable

from .events import Event, TurnResult


def _kill_tree(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if os.name == "nt":  # .cmd 래퍼가 띄운 node 자식까지 끝낸다
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
    else:
        proc.kill()


def run_process(cmd: list[str], stdin_text: str, parse_line: Callable[[str], list[Event]],
                on_event: Callable[[Event], None], cwd: Path, stop: threading.Event,
                timeout: float = 1800, env: dict | None = None) -> TurnResult:
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, encoding="utf-8", errors="replace", cwd=cwd, env=env)
    except OSError as e:
        return TurnResult("error", "", None, None, f"실행 실패: {e}")

    def feed():
        try:
            proc.stdin.write(stdin_text)
            proc.stdin.close()
        except OSError:  # 프로세스가 먼저 끝난 경우
            pass

    err: list[str] = []
    done = threading.Event()
    reason: list[str] = []

    def watch():
        deadline = time.monotonic() + timeout
        while not done.is_set():
            if stop.wait(0.2):
                reason.append("stopped")
            elif time.monotonic() > deadline:
                reason.append("timeout")
            else:
                continue
            _kill_tree(proc)
            return

    threads = [threading.Thread(target=feed, daemon=True),
               threading.Thread(target=lambda: err.append(proc.stderr.read()), daemon=True),
               threading.Thread(target=watch, daemon=True)]
    for t in threads:
        t.start()

    session_id, final, error, deltas = None, None, None, []
    for line in proc.stdout:
        for ev in parse_line(line):
            if ev.kind == "session":
                session_id = ev.session_id or session_id
            elif ev.kind == "delta":
                deltas.append(ev.text)
            elif ev.kind == "tool" and deltas and not deltas[-1].endswith("\n\n"):
                deltas.append("\n\n")  # 도구 호출 앞뒤 글을 구분
            elif ev.kind == "final":
                final = ev
            elif ev.kind == "error":
                error = ev
            on_event(ev)
    proc.wait()
    done.set()
    threads[1].join(timeout=5)
    stderr = "".join(err).strip()[-500:]

    if reason and reason[0] == "stopped":
        return TurnResult("stopped", "".join(deltas), session_id, None)
    if reason:
        return TurnResult("error", "".join(deltas), session_id, None, f"timeout ({timeout:.0f}s)")
    if error is not None or final is None or proc.returncode != 0:
        msg = (error.text if error else "") or stderr or f"exit {proc.returncode}, 최종 응답 없음"
        return TurnResult("error", "".join(deltas), session_id, None, msg)
    # Claude의 result는 마지막 메시지만 담으므로, 도구 호출 전에 쓴 글까지 흘러온 글 전체를 쓴다
    return TurnResult("ok", "".join(deltas).strip() or final.text, final.session_id or session_id, final.usage)
