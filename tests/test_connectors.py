import json
from pathlib import Path

from tiebreak.connectors import (Connector, agy_mcp_servers, claude_mcp_config_file, parse_agy_mcp_list,
                             parse_claude_mcp_list)

FIX = Path(__file__).parent / "fixtures"
USER_SERVERS = {"gemini-browser": {"type": "stdio", "command": "node", "args": ["C:\\a b\\server.js"], "env": {}}}


def _claude():
    return parse_claude_mcp_list((FIX / "claude_mcp_list.txt").read_text(encoding="utf-8"), USER_SERVERS)


def test_parse_claude_list():
    cs = {c.name: c for c in _claude()}
    hosted = cs["plugin:research-desk:reference-lookup-hosted"]
    assert hosted.kind == "http" and hosted.detail == "https://research-desk-checker.fly.dev/mcp" and hosted.usable
    assert cs["claude.ai PubMed"].kind == "claude.ai" and cs["claude.ai PubMed"].detail == "https://pubmed.mcp.claude.com/mcp"
    assert cs["plugin:playwright:playwright"].kind == "stdio" and not cs["plugin:playwright:playwright"].usable
    assert cs["gemini-browser"].usable
    assert "Checking MCP server health…" not in cs


def test_parse_agy_list():
    cs = {c.name: c for c in parse_agy_mcp_list((FIX / "agy_mcp_list.txt").read_text(encoding="utf-8"))}
    assert cs["semantic-scholar"].kind == "stdio" and cs["context7"].kind == "http" and "NAME" not in cs


def test_config_file_only_enabled_and_usable(tmp_path):
    cs = _claude()
    p = claude_mcp_config_file(["plugin:research-desk:reference-lookup-hosted", "gemini-browser",
                                "plugin:playwright:playwright", "없는것"], tmp_path, cs, USER_SERVERS)
    servers = json.loads(p.read_text(encoding="utf-8"))["mcpServers"]
    assert servers == {"plugin_research-desk_reference-lookup-hosted": {"type": "http", "url": "https://research-desk-checker.fly.dev/mcp"},
                       "gemini-browser": USER_SERVERS["gemini-browser"]}


def test_empty_enabled_gives_empty_servers(tmp_path):
    assert json.loads(claude_mcp_config_file([], tmp_path, [], {}).read_text()) == {"mcpServers": {}}


def test_agy_servers_copied_from_user_config(tmp_path):
    cfg = tmp_path / "mcp_config.json"
    cfg.write_text(json.dumps({"mcpServers": {"semantic-scholar": {"command": "s.exe"}, "zotero": {"command": "z"}}}))
    assert agy_mcp_servers(["semantic-scholar", "없는것"], cfg) == {"semantic-scholar": {"command": "s.exe"}}
    assert agy_mcp_servers(["x"], tmp_path / "missing.json") == {}


def test_list_uses_saved_copy_and_refreshes_behind(tmp_path, monkeypatch):
    import time

    from tiebreak import connectors
    monkeypatch.setenv("TIEBREAK_HOME", str(tmp_path))
    monkeypatch.setattr(connectors, "_CACHE", {})
    refreshed = []
    monkeypatch.setattr(connectors, "_refresh", lambda m: refreshed.append(m) or [])
    assert connectors.list_connectors("gemini") == [] and refreshed == ["gemini"]  # 저장본이 없으면 바로 읽는다
    row = {"name": "arxiv", "kind": "stdio", "detail": "x", "usable": True}
    connectors._write_json(connectors._cache_file("gemini"), [0, [row]])
    assert [c.name for c in connectors.list_connectors("gemini")] == ["arxiv"]  # 오래돼도 저장본을 먼저 쓴다
    time.sleep(0.2)
    assert refreshed == ["gemini", "gemini"]
