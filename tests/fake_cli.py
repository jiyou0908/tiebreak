"""테스트용 가짜 CLI: claude처럼 stdin 한 줄마다 한 턴을 답한다. 답에 자기 PID와 받은 인자를 담는다."""
import json
import os
import sys
import time

sys.stdin.reconfigure(encoding="utf-8")
sys.stdout.reconfigure(encoding="utf-8")


def emit(obj):
    print(json.dumps(obj, ensure_ascii=False), flush=True)


for line in sys.stdin:
    text = json.loads(line)["message"]["content"]
    emit({"type": "system", "subtype": "init", "session_id": "S1"})
    if text == "fail":
        print("boom", file=sys.stderr)
        sys.exit(3)
    if text == "sleep":
        time.sleep(30)
    if text == "tool":
        for t, tool in (("긴 분석", True), ("마무리", False)):
            emit({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": t}}})
            if tool:
                emit({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "WebSearch"}]}})
    if text == "info":
        text = json.dumps({"pid": os.getpid(), "argv": sys.argv[1:]})
    emit({"type": "result", "result": text, "session_id": "S1", "usage": {"output_tokens": 1}})
    if "--die-after" in sys.argv:
        sys.exit(0)
