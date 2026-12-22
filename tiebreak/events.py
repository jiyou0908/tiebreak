"""claude / agy의 stream-json 한 줄을 공통 Event로 바꾼다."""
from __future__ import annotations

import json
from dataclasses import dataclass


@dataclass
class Event:
    kind: str  # "session" | "delta" | "final" | "tool" | "rate_limit" | "error"
    text: str = ""
    session_id: str | None = None
    usage: dict | None = None
    data: dict | None = None


@dataclass
class TurnResult:
    status: str  # "ok" | "stopped" | "error"
    text: str
    session_id: str | None
    usage: dict | None
    error: str = ""


def _load(line: str) -> dict | None:
    try:
        obj = json.loads(line)
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None


def parse_claude_line(line: str) -> list[Event]:
    e = _load(line)
    if e is None:
        return []
    t = e.get("type")
    if t == "system" and e.get("subtype") == "init":
        return [Event("session", session_id=e.get("session_id"))]
    if t == "stream_event":
        delta = (e.get("event") or {}).get("delta") or {}
        if delta.get("type") == "text_delta":
            return [Event("delta", text=delta.get("text", ""))]
        return []
    if t == "assistant":
        content = (e.get("message") or {}).get("content") or []
        return [Event("tool", text=c.get("name", "")) for c in content if c.get("type") == "tool_use"]
    if t == "rate_limit_event":
        return [Event("rate_limit", data=e.get("rate_limit_info") or {})]
    if t == "result":
        if e.get("is_error"):
            return [Event("error", text=str(e.get("result", "")), session_id=e.get("session_id"))]
        return [Event("final", text=e.get("result") or "", session_id=e.get("session_id"), usage=e.get("usage"))]
    return []


def parse_agy_line(line: str) -> list[Event]:
    e = _load(line)
    if e is None:
        return []
    ev = e.get("event")
    if ev == "init":
        return [Event("session", session_id=e.get("conversation_id"))]
    if ev == "step_update":
        s = e.get("step_update") or {}
        if s.get("step_type") == "agent_response" and s.get("text_delta"):
            return [Event("delta", text=s["text_delta"])]
        if s.get("step_type") == "tool" and s.get("state") == "ACTIVE":
            return [Event("tool", text=s.get("tool_name", ""))]
        return []
    if ev == "result":
        r = e.get("result") or {}
        if r.get("status") != "SUCCESS":
            return [Event("error", text=r.get("response") or r.get("status", ""), session_id=r.get("conversation_id"))]
        return [Event("final", text=r.get("response") or "", session_id=r.get("conversation_id"), usage=r.get("usage"))]
    return []
