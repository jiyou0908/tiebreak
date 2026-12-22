"""커넥터(MCP) 목록 읽기와 켠 것만 넘기기 (spec 7.5). 사용자 전역 설정은 읽기만 한다."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from . import NO_WINDOW
from .settings import duet_home

_LINE = re.compile(r"^(?P<name>.+?): (?P<detail>.+?) - (?:✔|✘|-|⚠|!)")
_CACHE: dict[str, tuple[float, list]] = {}
CACHE_SECONDS = 600  # `claude mcp list`는 상태 확인 때문에 10초 넘게 걸린다


def mcp_key(name: str) -> str:
    """Claude는 도구 이름을 mcp__<서버>__<도구>로 만든다. 서버 이름을 예측 가능한 글자로 맞춘다."""
    return re.sub(r"[^A-Za-z0-9_-]", "_", name)


def _write_json(path: Path, obj) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, ensure_ascii=False)
    if not path.exists() or path.read_text(encoding="utf-8") != text:  # 켜 둔 CLI가 읽는 파일을 괜히 건드리지 않는다
        path.write_text(text, encoding="utf-8")
    return path


@dataclass
class Connector:
    name: str
    kind: str  # "http" | "stdio" | "claude.ai"
    detail: str  # URL 또는 명령
    usable: bool


def _claude_user_servers() -> dict:
    try:
        return json.loads((Path.home() / ".claude.json").read_text(encoding="utf-8")).get("mcpServers", {})
    except (OSError, ValueError):
        return {}


def parse_claude_mcp_list(text: str, user_servers: dict) -> list[Connector]:
    out = []
    for line in text.splitlines():
        m = _LINE.match(line.strip())
        if not m:
            continue
        name, detail = m["name"], m["detail"].removesuffix(" (HTTP)").removesuffix(" (SSE)")
        if name.startswith("claude.ai "):
            out.append(Connector(name, "claude.ai", detail, True))
        elif detail.startswith(("http://", "https://")):
            out.append(Connector(name, "http", detail, True))
        else:  # 플러그인 stdio 서버는 정의를 밖에서 읽을 수 없다
            out.append(Connector(name, "stdio", detail, name in user_servers))
    return out


def parse_agy_mcp_list(text: str) -> list[Connector]:
    out = []
    for line in text.splitlines()[1:]:
        parts = line.split(None, 3)
        if len(parts) == 4:
            out.append(Connector(parts[0], parts[1], parts[3], parts[2] == "enabled"))
    return out


def _cache_file(model: str) -> Path:
    return duet_home() / "run" / f"connectors-{model}.json"


def list_connectors(model: str) -> list[Connector]:
    """지난 목록이 있으면 바로 돌려주고, 오래됐으면 뒤에서 새로 읽는다."""
    hit = _CACHE.get(model)
    if not hit:
        try:
            at, rows = json.loads(_cache_file(model).read_text(encoding="utf-8"))
            hit = (at, [Connector(**r) for r in rows])
        except (OSError, ValueError, TypeError):
            return _refresh(model)
    if time.time() - hit[0] > CACHE_SECONDS:
        hit = (time.time(), hit[1])
        threading.Thread(target=_refresh, args=(model,), daemon=True).start()
    _CACHE[model] = hit
    return hit[1]


def _refresh(model: str) -> list[Connector]:
    exe = shutil.which("claude" if model == "claude" else "agy")
    if not exe:
        return []
    try:
        r = subprocess.run([exe, "mcp", "list"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return []
    found = parse_claude_mcp_list(r.stdout, _claude_user_servers()) if model == "claude" else parse_agy_mcp_list(r.stdout)
    if found:  # 읽기에 실패한 빈 목록으로 지난 목록을 덮지 않는다
        _CACHE[model] = (time.time(), found)
        _write_json(_cache_file(model), [time.time(), [asdict(c) for c in found]])
    return found


def claude_mcp_config_file(names: list[str], run_dir: Path, connectors: list[Connector] | None = None,
                           user_servers: dict | None = None) -> Path:
    servers = {}
    if names:
        connectors = list_connectors("claude") if connectors is None else connectors
        user_servers = _claude_user_servers() if user_servers is None else user_servers
        for c in connectors:
            if c.name not in names or not c.usable:
                continue
            servers[mcp_key(c.name)] = user_servers[c.name] if c.kind == "stdio" else {"type": "http", "url": c.detail}
    return _write_json(Path(run_dir) / "claude-mcp.json", {"mcpServers": servers})


def agy_mcp_servers(names: list[str], user_config: Path | None = None) -> dict:
    path = user_config or Path.home() / ".gemini" / "config" / "mcp_config.json"
    try:
        defs = json.loads(Path(path).read_text(encoding="utf-8")).get("mcpServers", {})
    except (OSError, ValueError):
        return {}
    return {n: defs[n] for n in names if n in defs}
