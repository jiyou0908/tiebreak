"""테스트용 가짜 CLI: stdin을 그대로 claude 형식의 result로 돌려준다."""
import json
import sys
import time

sys.stdin.reconfigure(encoding="utf-8")
sys.stdout.reconfigure(encoding="utf-8")
data = sys.stdin.read()
if "--fail" in sys.argv:
    print("boom", file=sys.stderr)
    sys.exit(3)
print(json.dumps({"type": "system", "subtype": "init", "session_id": "S1"}), flush=True)
if "--sleep" in sys.argv:
    time.sleep(float(sys.argv[sys.argv.index("--sleep") + 1]))
print(json.dumps({"type": "result", "result": data, "session_id": "S1", "usage": {"output_tokens": 1}}, ensure_ascii=False), flush=True)
