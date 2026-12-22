import json
import sys
import threading
import time
from pathlib import Path

import pytest

from tiebreak.adapters import TOOLS, AgyAdapter, ClaudeAdapter
from tiebreak.events import parse_claude_line
from tiebreak.runner import CliSession
from tiebreak.settings import Settings

FAKE = [sys.executable, str(Path(__file__).parent / "fake_cli.py")]


def _line(text):
    return json.dumps({"type": "user", "message": {"role": "user", "content": text}}, ensure_ascii=False) + "\n"


def _turn(s, text, stop=None, **kw):
    return s.turn(_line(text), lambda e: None, stop or threading.Event(), **kw)


@pytest.fixture
def session(tmp_path):
    s = CliSession(FAKE, parse_claude_line, tmp_path)
    yield s
    s.close()


class FakeClaude(ClaudeAdapter):
    """실제 어댑터의 재사용 규칙을 가짜 CLI로 시험한다."""
    extra: list = []

    def mcp_servers(self):
        return {}

    def build_cmd(self, session_id):
        return FAKE + ["--model", self.settings().claude_model, *self.extra] + (["--resume", session_id] if session_id else [])


@pytest.fixture
def adapter(tmp_path):
    conf = Settings()
    a = FakeClaude(tmp_path, tmp_path, lambda: conf, exe=sys.executable)
    a.conf = conf
    yield a
    a.close()


def _info(a, sid):
    r = a.run("info", "answer", sid, lambda e: None, threading.Event())
    assert r.status == "ok", r.error
    return json.loads(r.text)


def test_long_korean_roundtrip_in_one_process(session):
    msg = ('한글 "따옴표" \'작은\' \n줄바꿈 & | > ' * 2000)[:40000]
    for _ in range(2):
        r = _turn(session, msg)
        assert r.status == "ok" and r.text == msg and r.session_id == "S1"


def test_crash_mid_turn_is_error_with_stderr(session):
    r = _turn(session, "fail")
    assert r.status == "error" and "boom" in r.error and not session.alive


def test_stop_kills_process(session):
    stop = threading.Event()
    threading.Timer(0.5, stop.set).start()
    t = time.time()
    r = _turn(session, "sleep", stop)
    session.proc.wait(5)
    assert r.status == "stopped" and time.time() - t < 5 and not session.alive


def test_timeout_is_error(session):
    r = _turn(session, "sleep", timeout=1)
    assert r.status == "error" and "timeout" in r.error


def test_text_before_tool_call_is_kept(session):
    assert _turn(session, "tool").text == "긴 분석\n\n마무리"


def test_adapter_reuses_process_across_turns_and_roles(adapter):
    adapter.warm(lambda: None)
    pid = adapter._session.proc.pid
    first = _info(adapter, None)
    r = adapter.run("info", "review", "S1", lambda e: None, threading.Event())
    assert first["pid"] == json.loads(r.text)["pid"]
    assert adapter._session.proc.pid == pid


def test_adapter_restarts_with_resume_when_settings_change(adapter):
    first = _info(adapter, None)
    adapter.conf.claude_model = "sonnet"
    second = _info(adapter, "S1")
    assert second["pid"] != first["pid"] and second["argv"] == ["--model", "sonnet", "--resume", "S1"]


def test_adapter_restarts_when_other_session_or_folder(adapter, tmp_path):
    pids = [_info(adapter, None)["pid"], _info(adapter, "OTHER")["pid"]]
    adapter.cwd = tmp_path / "b"
    adapter.cwd.mkdir()
    pids.append(_info(adapter, "S1")["pid"])
    assert len(set(pids)) == 3


def test_adapter_recovers_when_process_died_while_idle(adapter):
    adapter.extra = ["--die-after"]
    first = _info(adapter, None)
    adapter._session.proc.wait(5)
    assert _info(adapter, "S1")["pid"] != first["pid"]


def test_close_idle_only_after_limit_and_close_prevents_restart(adapter):
    adapter.warm(lambda: None)
    adapter.close_idle(60)
    assert adapter._session.alive
    proc = adapter._session.proc
    adapter.close_idle(-1)
    proc.wait(5)
    assert adapter._session is None
    adapter.close()
    adapter.warm(lambda: None)
    assert adapter._session is None


def test_claude_cmd(tmp_path, monkeypatch):
    from tiebreak.connectors import Connector
    monkeypatch.setattr("tiebreak.connectors.list_connectors",
                        lambda model: [Connector("plugin:research-desk:reference-lookup-hosted", "http", "https://x.test/mcp", True)])
    a = ClaudeAdapter(tmp_path, tmp_path, Settings, exe="claude")
    new, old = a.build_cmd(None), a.build_cmd("S1")
    assert old[old.index("--resume") + 1] == "S1" and "--resume" not in new
    assert new[new.index("--tools") + 1] == TOOLS and not {"Write", "Edit", "Bash"} & set(TOOLS.split(","))
    assert new[new.index("--input-format") + 1] == "stream-json"
    assert new[new.index("--model") + 1] == "opus" and new[new.index("--effort") + 1] == "medium"
    assert "--strict-mcp-config" in new and "--disable-slash-commands" in new
    assert not any(arg.lstrip().startswith("{") for arg in new)
    assert json.loads(Path(new[new.index("--settings") + 1]).read_text()) == {"disableAllHooks": True}
    allowed = new[new.index("--allowedTools") + 1].split(",")
    assert allowed == ["WebSearch", "WebFetch", "mcp__plugin_research-desk_reference-lookup-hosted"]
    servers = json.loads(Path(new[new.index("--mcp-config") + 1]).read_text())["mcpServers"]
    assert list(servers) == ["plugin_research-desk_reference-lookup-hosted"]


def test_agy_cmd(tmp_path):
    a = AgyAdapter(tmp_path, tmp_path, Settings, exe="agy")
    old, new = a.build_cmd("C1"), a.build_cmd(None)
    assert old[old.index("--conversation") + 1] == "C1" and "--conversation" not in new
    assert new[new.index("--model") + 1] == "gemini-4-neon-medium"
    assert "-p" not in new and new[new.index("--input-format") + 1] == "stream-json"
    deny = json.loads(Path(new[new.index("--settings") + 1]).read_text())["permissions"]["deny"]
    assert {"write_file(*)", "run_command(*)", "command(*)", "unsandboxed(*)"} <= set(deny)
    assert a.env()["AGY_CLI_DISABLE_AUTO_UPDATE"] == "true"


def test_agy_stdin_line_format(tmp_path):
    line = AgyAdapter(tmp_path, tmp_path, Settings).stdin_line('질문 "따옴표"\n둘째 줄')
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
