from pathlib import Path

from tiebreak.events import parse_agy_line, parse_claude_line

FIX = Path(__file__).parent / "fixtures"


def _events(parser, name):
    return [e for line in (FIX / name).read_text(encoding="utf-8").splitlines() for e in parser(line)]


def _check_turn(ev):
    assert ev[0].kind == "session" and ev[0].session_id
    final = [e for e in ev if e.kind == "final"][-1]
    assert "".join(e.text for e in ev if e.kind == "delta").strip() == final.text.strip()
    assert final.usage["output_tokens"] > 0


def test_claude_turn_session_deltas_final():
    _check_turn(_events(parse_claude_line, "claude_turn.jsonl"))


def test_claude_rate_limit_event():
    assert any(e.kind == "rate_limit" and e.data for e in _events(parse_claude_line, "claude_turn.jsonl"))


def test_claude_tool_use_reported():
    assert any(e.kind == "tool" and e.text == "Read" for e in _events(parse_claude_line, "claude_tool_turn.jsonl"))


def test_agy_turn_session_deltas_final():
    _check_turn(_events(parse_agy_line, "agy_turn.jsonl"))


def test_agy_tool_use_reported():
    assert any(e.kind == "tool" and e.text == "read_file" for e in _events(parse_agy_line, "agy_tool_turn.jsonl"))


def test_agy_tool_reported_once_per_step():
    tools = [e for e in _events(parse_agy_line, "agy_tool_turn.jsonl") if e.kind == "tool"]
    assert len(tools) == 1


def test_non_json_and_unknown_lines_ignored():
    assert parse_claude_line("not json") == [] and parse_agy_line('{"event":"weird"}') == []
    assert parse_agy_line("") == [] and parse_claude_line("[1,2]") == []


def test_error_results():
    assert parse_claude_line('{"type":"result","is_error":true,"result":"Not logged in"}')[0].kind == "error"
    assert parse_agy_line('{"event":"result","result":{"status":"ERROR","response":"x"}}')[0].kind == "error"
