import json
import sys
import threading
import time
from pathlib import Path

from duet.adapters import ANSWER_TOOLS, READ_TOOLS, AgyAdapter, ClaudeAdapter
from duet.events import parse_claude_line
from duet.runner import run_process
from duet.settings import Settings

FAKE = [sys.executable, str(Path(__file__).parent / "fake_cli.py")]


def _run(cmd, msg, tmp_path, stop=None, **kw):
    return run_process(cmd, msg, parse_claude_line, lambda e: None, tmp_path, stop or threading.Event(), **kw)


def test_stdin_roundtrip_korean_long(tmp_path):
    msg = ('한글 "따옴표" \'작은\' \n줄바꿈 & | > ' * 2000)[:40000]
    r = _run(FAKE, msg, tmp_path)
    assert r.status == "ok" and r.text == msg and r.session_id == "S1"


def test_nonzero_exit_is_error_with_stderr(tmp_path):
    r = _run(FAKE + ["--fail"], "x", tmp_path)
    assert r.status == "error" and "boom" in r.error


def test_stop_kills_process(tmp_path):
    stop = threading.Event()
    threading.Timer(0.5, stop.set).start()
    t = time.time()
    r = _run(FAKE + ["--sleep", "30"], "x", tmp_path, stop)
    assert r.status == "stopped" and time.time() - t < 5


def test_timeout_is_error(tmp_path):
    r = _run(FAKE + ["--sleep", "30"], "x", tmp_path, timeout=1)
    assert r.status == "error" and "timeout" in r.error


def test_claude_cmd_roles(tmp_path, monkeypatch):
    monkeypatch.setattr("duet.connectors.list_connectors", lambda model: [])
    a = ClaudeAdapter(tmp_path, tmp_path, Settings, exe="claude")
    ans, rev = a.build_cmd("answer", None), a.build_cmd("review", "S1")
    assert ans[ans.index("--tools") + 1] == ANSWER_TOOLS and "--mcp-config" in ans
    assert rev[rev.index("--tools") + 1] == READ_TOOLS and "--mcp-config" not in rev
    assert rev[rev.index("--resume") + 1] == "S1" and "--resume" not in ans
    assert ans[ans.index("--model") + 1] == "opus" and ans[ans.index("--effort") + 1] == "medium"
    assert "--strict-mcp-config" in ans and "--disable-slash-commands" in ans
    assert not any(arg.lstrip().startswith("{") for arg in ans)
    assert json.loads(Path(ans[ans.index("--settings") + 1]).read_text()) == {"disableAllHooks": True}


def test_agy_cmd_roles(tmp_path):
    a = AgyAdapter(tmp_path, tmp_path, Settings, exe="agy")
    rev, ans = a.build_cmd("review", "C1"), a.build_cmd("answer", None)
    assert rev[rev.index("--conversation") + 1] == "C1" and "--conversation" not in ans
    assert ans[ans.index("--model") + 1] == "gemini-4-neon-medium"
    assert "-p" not in ans and ans[ans.index("--input-format") + 1] == "stream-json"
    perms = json.loads(Path(rev[rev.index("--settings") + 1]).read_text())["permissions"]
    assert {"write_file(*)", "run_command(*)"} <= set(perms["deny"])


def test_agy_stdin_line_format():
    line = AgyAdapter.stdin_line('질문 "따옴표"\n둘째 줄')
    assert json.loads(line) == {"event": "user", "message": {"role": "user", "content": '질문 "따옴표"\n둘째 줄'}}
    assert "\n" not in line.rstrip("\n")


def test_missing_executable_is_error(tmp_path, monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: None)
    r = ClaudeAdapter(tmp_path, tmp_path, Settings).run("x", "answer", None, lambda e: None, threading.Event())
    assert r.status == "error" and "claude" in r.error


def test_settings_roundtrip_and_corrupt(tmp_path):
    s = Settings.load(tmp_path)
    assert s.claude_model == "opus" and s.enabled["gemini"] == ["semantic-scholar"] and s.brief
    s.brief = False
    s.save(tmp_path)
    assert Settings.load(tmp_path).brief is False
    (tmp_path / "settings.json").write_text("{broken", encoding="utf-8")
    assert Settings.load(tmp_path).brief is True
