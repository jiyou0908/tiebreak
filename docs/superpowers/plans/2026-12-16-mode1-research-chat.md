# duet 모드 1 (세 명이 하는 연구 대화) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 브라우저 화면 하나에서 사용자·Claude·Antigravity(Gemini)가 공유 맥락으로 대화하는 로컬 프로그램 `duet`을 만든다.

**Architecture:** Python 표준 라이브러리 HTTP 서버가 매 턴 `claude -p` / `agy -p`를 세션 ID로 이어 부르고, stream-json 출력을 해석해 SSE로 브라우저에 흘린다. `Conversation`이 공유 기록과 모델별 "아직 못 본 발언" 대기열을 관리하고, `Orchestrator`가 단일/동시/반론 턴을 진행한다.

**Tech Stack:** Python 3.10 표준 라이브러리(서버·프로세스·JSON), pytest 9(테스트만), 브라우저 쪽 순수 JS + 저장소에 넣은 `marked.min.js`·`purify.min.js`.

**Spec:** `docs/specs/2026-12-16-mode1-research-chat-design.md` (v3, 확정)

## Global Constraints
- 런타임 의존성 0개. 표준 라이브러리만. pytest는 개발용.
- 서버는 `127.0.0.1`에만 바인딩. 모든 `/api` 요청은 실행 시 생성한 토큰 필요.
- 사용자의 CLI 전역 설정(`~/.claude`, `~/.gemini`, `agy mcp disable` 등)을 절대 수정하지 않는다.
- 기본 모델: Claude `--model opus --effort medium`, Antigravity `gemini-4-neon-medium`.
- 기본 켜진 커넥터: Claude `plugin:research-desk:reference-lookup-hosted`, Antigravity `semantic-scholar`. 답변 역할일 때만 붙임.
- 도구: 답변 `Read,Grep,Glob,WebSearch,WebFetch`, 검토·반론 `Read,Grep,Glob`. 파일 수정·셸 실행은 어떤 역할에도 없음.
- 저장 위치: `~/.duet/` (테스트에서는 환경변수 `DUET_HOME`으로 덮어씀).
- 모델 키는 코드 전체에서 `"claude"`, `"gemini"` 두 개만 쓴다. 화면 표시는 "Claude", "Antigravity (Gemini)".
- 화면·프롬프트 문구는 한국어.
- 간결 모드 기본 켬.
- 역할 소개는 두 모델 모두 세션 첫 메시지 맨 앞에 붙인다. spec 5.1의 `--append-system-prompt-file` 대신 이렇게 하는 이유: agy에 같은 옵션이 없어 한 방식으로 통일.

## Review Focus
1. **모델 호출 실패(로그인 만료, 한도 초과, 타임아웃)**: 그 모델에 보내려던 대기열은 지워지지 않고 다음 성공 호출 때 그대로 전달돼야 한다. → Task 4 `test_pending_kept_until_delivered`, Task 5 `test_failed_answer_not_forwarded_and_pending_kept`.
2. **긴 한국어·따옴표·줄바꿈이 섞인 입력(4만 자)**: 잘리거나 깨지지 않고 CLI에 그대로 전달돼야 한다. → Task 3 `test_stdin_roundtrip_korean_long`.
3. **프로그램이 턴 도중 꺼진 뒤 다시 열기**: 완료된 발언·세션 ID·대기열이 남아 이어서 대화할 수 있어야 한다. → Task 4 `test_reopen_restores_state`.
4. **턴 진행 중 브라우저 새로고침**: 완료된 발언과 "진행 중" 상태가 다시 보이고, 이후 출력이 계속 들어와야 한다. → Task 7 `test_state_reports_busy_and_transcript`.
5. **모델 출력에 HTML/스크립트가 섞임**: 실행되지 않고 글자로 보이거나 제거돼야 한다. → Task 8 수동 확인 단계.

---

## 파일 구조

```
pyproject.toml               패키지 정의, 진입점 duet = duet.__main__:main
duet/
  __init__.py
  __main__.py                인자 처리, 서버 시작, 브라우저 열기
  events.py                  Event, TurnResult, parse_claude_line, parse_agy_line
  runner.py                  run_process (하위 프로세스 실행·중지·타임아웃)
  adapters.py                ClaudeAdapter, AgyAdapter (명령 조립)
  settings.py                Settings (모델, 간결 모드, 켜진 커넥터) 저장/불러오기
  connectors.py              커넥터 목록 읽기, Claude용 mcp-config 파일 생성
  conversation.py            Utterance, Conversation (기록, 대기열, 저장, 내보내기)
  orchestrator.py            Orchestrator (단일/동시/반론/중지)
  prompts.py                 역할 설명 문구와 메시지 조립
  server.py                  HTTP + SSE + 토큰 확인
  static/index.html, app.js, style.css, marked.min.js, purify.min.js
tests/
  fixtures/                  Task 1에서 녹화한 실제 CLI 출력
  fake_cli.py                테스트용 가짜 CLI
  test_events.py, test_runner.py, test_conversation.py,
  test_orchestrator.py, test_connectors.py, test_server.py
docs/specs/cli-findings.md   Task 1 확인 결과
```

---

### Task 1: CLI 미확인 사항 확인 + 출력 녹화 (spike, 제품 코드 없음)

**Files:**
- Create: `docs/specs/cli-findings.md`
- Create: `tests/fixtures/claude_turn.jsonl`, `tests/fixtures/claude_tool_turn.jsonl`, `tests/fixtures/agy_turn.jsonl`, `tests/fixtures/agy_tool_turn.jsonl`, `tests/fixtures/claude_mcp_list.txt`, `tests/fixtures/agy_mcp_list.txt`

**Interfaces:**
- Produces: 아래 질문 7개의 답(뒤 Task들의 명령 조립이 이 결과를 따른다), 테스트용 녹화 파일.

모든 실험은 빈 임시 폴더에서 실행한다(사용자 프로젝트 폴더 금지). 실험에서 전역 설정 파일을 수정하지 않는다.

- [ ] **Step 1: 프로젝트 초기화**

Run: `git init` (프로젝트 루트). `docs/`, `debate.py`, `sample/`는 첫 커밋에 넣지 말고 `debate.py`와 `sample/`은 `.gitignore`에 추가. `.gitignore`에 `__pycache__/`, `.pytest_cache/`도 추가.

- [ ] **Step 2: 아래 질문을 실제 실행으로 확인하고 `cli-findings.md`에 질문별 "명령 / 결과 / 결정"으로 기록**

| # | 질문 | 결정 규칙 |
|---|---|---|
| Q1 | `claude -p`(프롬프트 인자 없이)가 stdin의 메시지를 프롬프트로 읽는가 | 읽으면 메시지는 stdin. 안 읽으면 `--input-format stream-json` 사용, 그 메시지 형식 기록 |
| Q2 | `claude`에 `--settings <파일경로>`, `--mcp-config <파일경로>`가 파일 경로로 동작하는가 (Windows `.cmd` 인자에 JSON 문자열을 넣지 않기 위해) | 파일 경로 방식이 기본. 안 되면 대안 기록 |
| Q3 | `--disable-slash-commands` 추가 시 "OK" 턴의 입력 토큰(`cache_creation`+`cache_read`+`input`)이 0.8만에서 얼마로 줄어드는가 | 기록만 |
| Q4 | claude.ai 커넥터(예: `claude.ai PubMed`)를 `--strict-mcp-config` + `--mcp-config`로 다시 넣을 수 있는가 | 안 되면 `connectors.py`에서 `usable=False`로 표시 |
| Q5 | `agy --input-format stream-json --output-format stream-json`의 stdin 메시지 형식과, 이때 `-p` 인자가 필요한지 | 메시지 형식을 그대로 기록 → Task 3 `AgyAdapter`가 사용 |
| Q6 | `agy --mode plan`에서 웹 검색과 MCP(semantic-scholar) 호출이 되는가 | 안 되면 답변 역할은 `--mode` 없이 실행하고 그 사실과 위험(쓰기 도구 노출)을 기록, 사용자에게 보고 |
| Q7 | `agy`에서 전역 설정을 건드리지 않고 한 세션만 개인 스킬·훅·`AGENTS.md`·MCP를 끄고 원하는 MCP만 켜는 방법: ① `--settings` JSON 키 ② `--disable-slash-commands` ③ 설정 폴더를 바꾸는 환경변수(있다면 `~/.duet/agy-home`에 선택한 `mcp_config.json`만 두고 로그인 유지 여부 확인) | 되는 방법 중 가장 단순한 것 채택. 아무것도 안 되면 "agy 커넥터 끄기 불가, 전부 켜진 채 사용"을 기록하고 사용자에게 보고 |

- [ ] **Step 3: 녹화**

Q1·Q2·Q5·Q7 결정대로 조립한 명령으로 다음을 실행해 stdout을 그대로 저장:
- `claude_turn.jsonl`: "OK라고만 답해" 한 턴 (`--include-partial-messages` 포함)
- `claude_tool_turn.jsonl`: 작업 폴더의 파일 하나를 Read로 읽게 하는 턴
- `agy_turn.jsonl`, `agy_tool_turn.jsonl`: 같은 두 턴
- `claude_mcp_list.txt` = `claude mcp list` 출력, `agy_mcp_list.txt` = `agy mcp list` 출력

녹화 파일에 개인정보(이메일, 토큰, 경로의 사용자명)가 있으면 `USER`로 바꿔 저장.

- [ ] **Step 4: Commit**

```bash
git add .gitignore docs/specs/cli-findings.md tests/fixtures
git commit -m "chore: record CLI findings and stream fixtures"
```

---

### Task 2: 이벤트 해석 (`events.py`) + 패키지 뼈대

**Files:**
- Create: `pyproject.toml`, `duet/__init__.py`, `duet/events.py`
- Test: `tests/test_events.py`

**Interfaces:**
- Consumes: Task 1 녹화 파일
- Produces:
```python
@dataclass
class Event:
    kind: str            # "session" | "delta" | "final" | "tool" | "rate_limit" | "error"
    text: str = ""
    session_id: str | None = None
    usage: dict | None = None
    data: dict | None = None   # rate_limit 원본 등

@dataclass
class TurnResult:
    status: str          # "ok" | "stopped" | "error"
    text: str
    session_id: str | None
    usage: dict | None
    error: str = ""

def parse_claude_line(line: str) -> list[Event]
def parse_agy_line(line: str) -> list[Event]
```

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def _events(parser, name):
    return [e for line in (FIX / name).read_text(encoding="utf-8").splitlines() for e in parser(line)]

def test_claude_turn_session_deltas_final():
    ev = _events(parse_claude_line, "claude_turn.jsonl")
    assert ev[0].kind == "session" and ev[0].session_id
    final = [e for e in ev if e.kind == "final"][-1]
    assert "".join(e.text for e in ev if e.kind == "delta") == final.text
    assert final.usage["output_tokens"] > 0

def test_claude_rate_limit_event():
    assert any(e.kind == "rate_limit" for e in _events(parse_claude_line, "claude_turn.jsonl"))

def test_claude_tool_use_reported():
    assert any(e.kind == "tool" and e.text == "Read" for e in _events(parse_claude_line, "claude_tool_turn.jsonl"))

def test_agy_turn_session_deltas_final():   # agy_turn.jsonl로 claude와 같은 세 단언
def test_agy_tool_use_reported():           # agy_tool_turn.jsonl, tool 이벤트 1개 이상

def test_non_json_and_unknown_lines_ignored():
    assert parse_claude_line("not json") == [] and parse_agy_line('{"event":"weird"}') == []

def test_error_results():
    assert parse_claude_line('{"type":"result","is_error":true,"result":"Not logged in"}')[0].kind == "error"
    assert parse_agy_line('{"event":"result","result":{"status":"ERROR","response":"x"}}')[0].kind == "error"
```

- [ ] **Step 2: 실행해 실패 확인** — Run: `pytest tests/test_events.py -v` / Expected: ImportError

- [ ] **Step 3: `pyproject.toml`(이름 `duet`, `requires-python = ">=3.10"`, 의존성 없음, `[project.scripts] duet = "duet.__main__:main"`, `[tool.setuptools.package-data] duet = ["static/*"]`)와 `events.py` 구현**

매핑(Task 1 녹화로 최종 확인):
- Claude: `type=system,subtype=init` → session(`session_id`) / `type=stream_event`의 `event.delta.type=text_delta` → delta(`event.delta.text`) / `type=assistant`의 content 중 `type=tool_use` → tool(`name`) / `type=rate_limit_event` → rate_limit(`data=rate_limit_info`) / `type=result` → `is_error`면 error, 아니면 final(`result`, `usage`, `session_id`).
- agy: `event=init` → session(`conversation_id`) / `step_update.text_delta` (step_type `agent_response`) → delta / 도구 step(Task 1에서 확인한 step_type) → tool / `event=result` → status `SUCCESS`면 final(`response`, `usage`), 아니면 error.

- [ ] **Step 4: 통과 확인** — Run: `pytest tests/test_events.py -v` / Expected: 7 passed

- [ ] **Step 5: Commit** — `git commit -m "feat: parse claude/agy stream-json events"`

---

### Task 3: 프로세스 실행기 + 어댑터 (`runner.py`, `adapters.py`, `settings.py`)

**Files:**
- Create: `duet/runner.py`, `duet/adapters.py`, `duet/settings.py`, `tests/fake_cli.py`
- Test: `tests/test_runner.py`

**Interfaces:**
- Consumes: `Event`, `TurnResult`, `parse_*_line` (Task 2), Task 1 Q1·Q2·Q5·Q6·Q7 결정
- Produces:
```python
# runner.py
def run_process(cmd: list[str], stdin_text: str, parse_line: Callable[[str], list[Event]],
                on_event: Callable[[Event], None], cwd: Path, stop: threading.Event,
                timeout: float = 1800) -> TurnResult

# settings.py
DEFAULT_ENABLED = {"claude": ["plugin:research-desk:reference-lookup-hosted"], "gemini": ["semantic-scholar"]}
@dataclass
class Settings:
    claude_model: str = "opus"; claude_effort: str = "medium"
    gemini_model: str = "gemini-4-neon-medium"
    brief: bool = True
    enabled: dict[str, list[str]] = field(default_factory=lambda: copy.deepcopy(DEFAULT_ENABLED))
    @classmethod
    def load(cls, home: Path) -> "Settings"      # home/settings.json, 없거나 깨졌으면 기본값
    def save(self, home: Path) -> None
def duet_home() -> Path                          # DUET_HOME 또는 ~/.duet, 없으면 생성

# adapters.py
ANSWER_TOOLS = "Read,Grep,Glob,WebSearch,WebFetch"; READ_TOOLS = "Read,Grep,Glob"
class ModelAdapter(Protocol):
    key: str
    def run(self, message: str, role: str, session_id: str | None,
            on_event: Callable[[Event], None], stop: threading.Event) -> TurnResult
class ClaudeAdapter:   # key = "claude"
    def __init__(self, cwd: Path, home: Path, settings: Callable[[], Settings], exe: str | None = None)
    def build_cmd(self, role: str, session_id: str | None) -> list[str]
class AgyAdapter:      # key = "gemini", 같은 생성자·메서드
```

- [ ] **Step 1: 가짜 CLI 작성** — `tests/fake_cli.py`: stdin 전체를 읽어 `{"type":"system","subtype":"init","session_id":"S1"}`, 받은 stdin을 그대로 담은 `{"type":"result","result":<stdin>,"usage":{"output_tokens":1}}`를 출력. 인자 `--sleep N`이면 결과 전에 N초 대기, `--fail`이면 stderr에 `boom` 출력 후 exit 3.

- [ ] **Step 2: 실패하는 테스트 작성**

```python
FAKE = [sys.executable, str(Path(__file__).parent / "fake_cli.py")]

def test_stdin_roundtrip_korean_long(tmp_path):
    msg = ('한글 "따옴표" \'작은\' \n줄바꿈 & | > ' * 2000)[:40000]
    r = run_process(FAKE, msg, parse_claude_line, lambda e: None, tmp_path, threading.Event())
    assert r.status == "ok" and r.text == msg and r.session_id == "S1"

def test_nonzero_exit_is_error_with_stderr(tmp_path):
    r = run_process(FAKE + ["--fail"], "x", parse_claude_line, lambda e: None, tmp_path, threading.Event())
    assert r.status == "error" and "boom" in r.error

def test_stop_kills_process(tmp_path):
    stop = threading.Event(); threading.Timer(0.5, stop.set).start()
    t = time.time()
    r = run_process(FAKE + ["--sleep", "30"], "x", parse_claude_line, lambda e: None, tmp_path, stop)
    assert r.status == "stopped" and time.time() - t < 5

def test_timeout_is_error(tmp_path):
    r = run_process(FAKE + ["--sleep", "30"], "x", parse_claude_line, lambda e: None, tmp_path, threading.Event(), timeout=1)
    assert r.status == "error" and "timeout" in r.error

def test_claude_cmd_roles(tmp_path):
    a = ClaudeAdapter(tmp_path, tmp_path, Settings, exe="claude")
    ans, rev = a.build_cmd("answer", None), a.build_cmd("review", "S1")
    assert ans[ans.index("--tools") + 1] == ANSWER_TOOLS and "--mcp-config" in ans
    assert rev[rev.index("--tools") + 1] == READ_TOOLS and "--mcp-config" not in rev
    assert rev[rev.index("--resume") + 1] == "S1" and "--resume" not in ans
    assert ans[ans.index("--model") + 1] == "opus" and ans[ans.index("--effort") + 1] == "medium"
    assert "--strict-mcp-config" in ans and "--disable-slash-commands" in ans
    assert not any(arg.lstrip().startswith("{") for arg in ans)   # JSON은 파일 경로로만

def test_agy_cmd_roles(tmp_path):
    a = AgyAdapter(tmp_path, tmp_path, Settings, exe="agy")
    rev, ans = a.build_cmd("review", "C1"), a.build_cmd("answer", None)
    assert rev[rev.index("--conversation") + 1] == "C1" and "--conversation" not in ans
    assert ans[ans.index("--model") + 1] == "gemini-4-neon-medium"
```

- [ ] **Step 3: 실패 확인** — Run: `pytest tests/test_runner.py -v` / Expected: ImportError

- [ ] **Step 4: 구현**
- `run_process`: `subprocess.Popen(cmd, stdin=PIPE, stdout=PIPE, stderr=PIPE, text=True, encoding="utf-8", errors="replace", cwd=cwd)`. stdin은 별도 스레드에서 쓰고 닫는다(큰 입력에서 파이프 교착 방지). stderr도 별도 스레드로 모은다. 감시 스레드가 `stop` 또는 `timeout`이면 `proc.kill()`(Windows에서 `.cmd`가 만든 자식까지 끝내려면 `taskkill /T /F /PID`). stdout을 한 줄씩 `parse_line`→`on_event`. 결과: 중지면 `stopped`(그때까지 delta 합친 텍스트), error 이벤트·비정상 종료·final 없음이면 `error`(stderr 끝 500자 포함, 타임아웃이면 `"timeout"` 포함), 아니면 `ok`.
- `ClaudeAdapter.build_cmd`: Task 1 결정 + `-p --output-format stream-json --verbose --include-partial-messages --settings <home/run/claude-settings.json> --strict-mcp-config --disable-slash-commands --tools <역할별> --model <s.claude_model> --effort <s.claude_effort>`, `answer`일 때만 `--mcp-config <connectors.claude_mcp_config_file(...)>` (Task 6 전까지는 `home/run/claude-mcp.json`에 `{"mcpServers":{}}`를 쓰는 임시 함수로 대체하고 Task 6에서 교체), 세션 있으면 `--resume`. `claude-settings.json` 내용은 `{"disableAllHooks": true}`.
- `AgyAdapter.build_cmd`: Task 1 Q5·Q6·Q7 결정대로. `run()`은 Q5 형식으로 stdin을 만든다.
- 실행 파일은 `shutil.which`로 찾고, 없으면 `run()`이 `TurnResult("error", "", None, None, "claude 실행 파일을 찾을 수 없음")`.

- [ ] **Step 5: 통과 확인** — Run: `pytest tests/test_runner.py -v` / Expected: 6 passed

- [ ] **Step 6: Commit** — `git commit -m "feat: process runner and claude/agy adapters"`

---

### Task 4: 대화 기록과 대기열 (`conversation.py`, `prompts.py`)

**Files:**
- Create: `duet/conversation.py`, `duet/prompts.py`
- Test: `tests/test_conversation.py`

**Interfaces:**
- Produces:
```python
@dataclass
class Utterance:
    id: int; speaker: str          # "user" | "claude" | "gemini"
    role: str                      # "prompt" | "answer" | "review" | "rebut"
    text: str; status: str = "ok"  # "ok" | "stopped" | "error"
    usage: dict | None = None; ts: str = ""

class Conversation:
    id: str; cwd: Path; utterances: list[Utterance]
    session_ids: dict[str, str | None]       # {"claude": ..., "gemini": ...}
    @classmethod
    def create(cls, home: Path, cwd: Path) -> "Conversation"   # id = "YYYYMMDD-HHMMSS"
    @classmethod
    def open(cls, home: Path, conv_id: str) -> "Conversation"
    @staticmethod
    def list(home: Path) -> list[dict]       # [{"id", "title"(첫 사용자 발언 40자), "updated"}], 최신순
    def add(self, speaker: str, role: str, text: str, status: str = "ok", usage: dict | None = None) -> Utterance
    def compose(self, model: str, instruction: str) -> tuple[str, list[int]]
    def mark_delivered(self, model: str, ids: list[int]) -> None
    def set_session(self, model: str, session_id: str) -> None
    def export_markdown(self) -> str

# prompts.py
NAMES = {"claude": "Claude", "gemini": "Gemini"}
ROLE_KO = {"answer": "답변", "review": "검토", "rebut": "반론"}   # 태그: <사용자>, <{NAMES[x]} {ROLE_KO[role]}>
def intro(model: str) -> str
def instruction(model: str, role: str, brief: bool) -> str
```

대기열 규칙: `add`에서 `status == "ok"`인 발언만 대기열에 넣는다. 사용자 발언 → 두 모델 모두, 모델 X 발언 → 상대 모델만. `compose`는 대기열을 비우지 않고 `(메시지, 포함된 id 목록)`을 돌려주며, 호출이 성공한 뒤에만 `mark_delivered`로 지운다.

`compose` 메시지 형식 (spec 6.1):
```
[공유된 발언 — 네가 아직 못 본 것]
<사용자>
…
</사용자>
<Gemini 답변>
…
</Gemini 답변>

[이번 차례]
{instruction}
```
대기열이 비었으면 첫 블록은 생략한다.

`prompts.py` 문구 (정확히 이대로, `{me}`·`{other}`는 NAMES):
- `intro` (Orchestrator가 세션 첫 메시지 맨 앞에 붙임): `너는 {me}다. 사용자, 그리고 {other}와 셋이서 연구 아이디어를 함께 검토하는 대화에 참여한다. 다른 참여자의 발언은 [공유된 발언] 블록으로 전달된다. 파일 수정이나 명령 실행은 하지 않는다.`
- answer: `역할: 답변. 사용자의 마지막 요청에 답하라. 필요하면 자료를 검색하고 출처를 밝혀라.`
- review: `역할: 검토. 위 {other} 답변의 틀린 점, 빠진 근거, 동의/반대 의견을 10줄 이내로 써라. 새 조사를 길게 하지 마라.`
- rebut: `역할: 반론. 위 {other} 답변 중 동의하지 않는 부분에 근거를 들어 반론하고, 보완할 점을 제시하라.`
- brief(간결 모드일 때 끝에): `규칙: 결론 먼저, 인사·서론·질문 되풀이 금지. 필요한 만큼만, 표·목록 우선. 동의하는 부분은 한 줄로 묶어라. 상대 발언은 다시 인용하지 말고 "{other}의 2번 주장"처럼 가리켜라. 마지막 줄에 확인하지 못한 것이나 근거가 약한 것을 한 줄로 적어라.`

저장: `home/conversations/<id>/transcript.jsonl`(발언마다 한 줄 append 후 flush), `meta.json`(cwd, session_ids, pending)은 임시 파일에 쓰고 `os.replace`로 교체.

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_user_goes_to_both_model_only_to_other(tmp_path):
    c = Conversation.create(tmp_path, tmp_path)
    c.add("user", "prompt", "질문"); c.add("gemini", "answer", "답")
    msg_c, ids_c = c.compose("claude", "역할: 검토")
    msg_g, ids_g = c.compose("gemini", "역할: 답변")
    assert "<사용자>\n질문\n</사용자>" in msg_c and "<Gemini 답변>\n답\n</Gemini 답변>" in msg_c
    assert "답" not in msg_g.split("[이번 차례]")[0].replace("질문", "") and len(ids_g) == 1

def test_pending_kept_until_delivered(tmp_path):
    c = Conversation.create(tmp_path, tmp_path); c.add("user", "prompt", "A")
    _, ids = c.compose("claude", "x")
    assert "A" in c.compose("claude", "x")[0]          # 아직 전달 안 됨 → 그대로
    c.mark_delivered("claude", ids)
    assert "[공유된 발언" not in c.compose("claude", "x")[0]

def test_failed_or_stopped_not_queued(tmp_path):
    c = Conversation.create(tmp_path, tmp_path)
    c.add("gemini", "answer", "부분", status="stopped"); c.add("gemini", "answer", "오류", status="error")
    assert "[공유된 발언" not in c.compose("claude", "x")[0]

def test_reopen_restores_state(tmp_path):
    c = Conversation.create(tmp_path, tmp_path)
    c.add("user", "prompt", "질문"); c.set_session("claude", "S1")
    d = Conversation.open(tmp_path, c.id)
    assert [u.text for u in d.utterances] == ["질문"] and d.session_ids["claude"] == "S1"
    assert "질문" in d.compose("gemini", "x")[0]

def test_list_and_export(tmp_path):
    c = Conversation.create(tmp_path, tmp_path); c.add("user", "prompt", "연구 질문"); c.add("claude", "answer", "답")
    assert Conversation.list(tmp_path)[0]["title"] == "연구 질문"
    md = c.export_markdown(); assert "## 사용자" in md and "## Claude (답변)" in md

def test_instruction_variants():
    assert instruction("claude", "review", brief=False).startswith("역할: 검토. 위 Gemini 답변")
    assert "결론 먼저" in instruction("gemini", "answer", brief=True)
    assert "결론 먼저" not in instruction("gemini", "answer", brief=False)
    assert intro("gemini").startswith("너는 Gemini다.") and "Claude" in intro("gemini")
```

- [ ] **Step 2: 실패 확인** — `pytest tests/test_conversation.py -v` / Expected: ImportError
- [ ] **Step 3: 구현** (위 Interfaces와 규칙대로)
- [ ] **Step 4: 통과 확인** — Expected: 6 passed
- [ ] **Step 5: Commit** — `git commit -m "feat: shared conversation log with per-model pending queues"`

---

### Task 5: 턴 진행 (`orchestrator.py`)

**Files:**
- Create: `duet/orchestrator.py`
- Test: `tests/test_orchestrator.py`

**Interfaces:**
- Consumes: `ModelAdapter`, `TurnResult`, `Event` (Task 2·3), `Conversation`, `instruction` (Task 4), `Settings`
- Produces:
```python
class Busy(Exception): ...
class Orchestrator:
    def __init__(self, conv: Conversation, adapters: dict[str, ModelAdapter],
                 settings: Callable[[], Settings], publish: Callable[[dict], None])
    conv: Conversation                     # 서버가 새 대화/열기 때 교체
    busy: bool
    def send(self, text: str, mode: str, answerer: str | None) -> None   # mode "single" | "both"; 바쁘면 Busy
    def rebut(self) -> None                                              # 바쁘면 Busy
    def stop(self) -> None
    def wait(self, timeout: float | None = None) -> None                 # 테스트용
```
`publish`로 보내는 이벤트(서버가 그대로 SSE로 전달):
`{"type":"user","id","text"}`, `{"type":"start","model","role"}`, `{"type":"delta","model","text"}`, `{"type":"tool","model","name"}`, `{"type":"end","model","role","id","status","text","usage","error"}`, `{"type":"rate_limit","model","data"}`, `{"type":"busy","value":bool}`

진행 규칙 (spec 6.2·6.3·6.4):
- 한 모델 호출 = (세션 ID가 없으면 `intro(model) + "\n\n"`) + `compose(model, instruction(model, role, settings().brief))` → `adapter.run` → 결과를 `conv.add(model, role, text, status, usage)` → `ok`면 `mark_delivered`, 세션 ID 저장.
- single: 사용자 발언 추가 → answerer `answer` → answer가 `ok`일 때만 상대 `review`.
- both: 사용자 발언 추가 → 두 모델 `answer`를 스레드 두 개로 병렬.
- rebut: 두 모델 `rebut` 병렬. 직전 턴 결과가 대기열에 있어야 의미가 있으므로 그대로 compose.
- 모든 작업은 별도 스레드에서. 시작 시 `busy=True` 발행, 끝나면 `False`.
- stop: 공용 `threading.Event`를 set → 진행 중 호출이 모두 `stopped`, 남은 단계(검토)는 실행하지 않음.

- [ ] **Step 1: 실패하는 테스트 작성** — `tests/fakes.py`에 `FakeAdapter(key, replies: list[TurnResult], delay: float = 0)`: 결과 텍스트를 글자 단위 delta 이벤트로 `on_event`에 흘린 뒤 받은 `(message, role, session_id)`를 `calls`에 기록, `replies`를 순서대로 반환. `delay` 옵션이면 stop이 set될 때까지 대기 후 `stopped` 반환.

```python
def test_single_answer_then_review_and_review_reaches_answerer_next_turn(tmp_path): 
    # gemini 답변 → claude 검토. claude 호출 메시지에 "<Gemini 답변>"과 "역할: 검토" 포함.
    # 두 번째 send에서 gemini 호출 메시지에 "<Claude 검토>" 포함.
def test_both_mode_runs_two_answers_in_parallel(tmp_path):
    # 각 FakeAdapter delay=0.5 → 전체 1.0초 미만, 둘 다 role "answer"
def test_failed_answer_not_forwarded_and_pending_kept(tmp_path):
    # gemini가 error 반환 → claude 호출 0회. 다음 send에서 gemini 메시지에 첫 질문과 두 번째 질문 모두 포함
def test_busy_rejects_second_send(tmp_path):
    # delay 중 send → Busy
def test_stop_marks_stopped_and_skips_review(tmp_path):
    # single, answerer delay → stop() → end 이벤트 status "stopped", reviewer 호출 0회, 이후 busy False
def test_session_id_saved_and_first_flag(tmp_path):
    # 첫 호출 메시지는 "너는 Gemini다."로 시작, TurnResult.session_id="C1" 저장 후 두 번째 호출은 session_id="C1", 소개 문구 없음
```

- [ ] **Step 2: 실패 확인** — `pytest tests/test_orchestrator.py -v` / Expected: ImportError
- [ ] **Step 3: 구현**
- [ ] **Step 4: 통과 확인** — Expected: 6 passed
- [ ] **Step 5: Commit** — `git commit -m "feat: orchestrate single, both and rebut turns"`

---

### Task 6: 커넥터 목록과 켜고 끄기 (`connectors.py`)

**Files:**
- Create: `duet/connectors.py`
- Modify: `duet/adapters.py` (Task 3의 임시 mcp-config 함수를 교체, agy 쪽은 Task 1 Q7 결정 적용)
- Test: `tests/test_connectors.py`

**Interfaces:**
- Consumes: `Settings.enabled`, Task 1 Q4·Q7 결정, 녹화된 `*_mcp_list.txt`
- Produces:
```python
@dataclass
class Connector:
    name: str; kind: str      # "http" | "stdio" | "claude.ai"
    detail: str               # URL 또는 명령
    usable: bool              # False면 화면에 "이 모드에서 사용 불가"
def parse_claude_mcp_list(text: str) -> list[Connector]
def parse_agy_mcp_list(text: str) -> list[Connector]
def list_connectors(model: str) -> list[Connector]          # CLI 실행 결과를 60초 캐시
def claude_mcp_config_file(names: list[str], run_dir: Path) -> Path
```
- `claude_mcp_config_file`: 켜진 이름마다 `claude mcp get <name>`의 Type/URL/Command/Args/Env를 읽어 `{"mcpServers": {name: {...}}}`를 `run_dir/claude-mcp.json`에 쓴다. `usable=False` 항목은 건너뜀.
- 목록 해석: `claude mcp list`의 `이름: 상세 - 상태` 줄, `claude.ai ` 접두사는 `kind="claude.ai"`(Q4 결과에 따라 usable). `agy mcp list`는 표(NAME TYPE STATUS COMMAND/URL).

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_parse_claude_list():
    cs = parse_claude_mcp_list((FIX / "claude_mcp_list.txt").read_text(encoding="utf-8"))
    names = {c.name for c in cs}
    assert "plugin:research-desk:reference-lookup-hosted" in names
    assert all(c.kind == "claude.ai" for c in cs if c.name.startswith("claude.ai "))
def test_parse_agy_list():
    assert "semantic-scholar" in {c.name for c in parse_agy_mcp_list((FIX / "agy_mcp_list.txt").read_text(encoding="utf-8"))}
def test_config_file_only_enabled(tmp_path, monkeypatch):
    # claude mcp get 호출을 monkeypatch로 대체: http, URL https://example.test/mcp
    p = claude_mcp_config_file(["a"], tmp_path)
    assert json.loads(p.read_text())["mcpServers"] == {"a": {"type": "http", "url": "https://example.test/mcp"}}
def test_empty_enabled_gives_empty_servers(tmp_path):
    assert json.loads(claude_mcp_config_file([], tmp_path).read_text()) == {"mcpServers": {}}
```

- [ ] **Step 2: 실패 확인** / **Step 3: 구현** / **Step 4: 통과 확인** (Expected: 4 passed, 그리고 `pytest -q` 전체 통과)
- [ ] **Step 5: Commit** — `git commit -m "feat: list connectors and pass only enabled ones"`

---

### Task 7: 서버 (`server.py`)

**Files:**
- Create: `duet/server.py`
- Test: `tests/test_server.py`

**Interfaces:**
- Consumes: `Orchestrator`, `Busy` (Task 5), `Conversation` (Task 4), `Settings`, `duet_home` (Task 3), `list_connectors` (Task 6)
- Produces:
```python
def make_server(home: Path, cwd: Path, adapters: dict[str, ModelAdapter], port: int = 0) -> tuple[ThreadingHTTPServer, str]
    # (server, token). 시작 시 가장 최근 대화를 열고, 없으면 새로 만든다.
```

엔드포인트 (`/api/*`는 헤더 `X-Duet-Token` 또는 쿼리 `t`가 토큰과 `hmac.compare_digest`로 같아야 함, 아니면 403. `Origin` 헤더가 있으면 `http://127.0.0.1:<port>`만 허용, 아니면 403):

| 메서드 경로 | 본문 → 응답 |
|---|---|
| `GET /` | `static/index.html` (토큰 검사 없음, 페이지 JS가 주소의 `t`를 읽음) |
| `GET /static/<파일>` | `static/`의 허용 목록 파일만. 그 외 404 |
| `GET /api/events?t=` | SSE. 연결마다 큐 하나, `publish`가 모든 큐에 넣음. 15초마다 `: ping` |
| `GET /api/state` | `{"conversation": {"id", "utterances":[...]}, "busy", "settings", "conversations": [...]}` |
| `POST /api/send` | `{"text","mode","answerer"}` → 202, 바쁘면 409, 빈 텍스트 400 |
| `POST /api/rebut`, `/api/stop` | 202 / 409 |
| `POST /api/new`, `/api/open` `{"id"}` | 바쁘면 409. 대화 교체 후 state 반환 |
| `GET /api/connectors?model=` | `[{"name","kind","detail","usable","enabled"}]` |
| `POST /api/settings` | Settings 필드 일부 `{"claude_model","claude_effort","gemini_model","brief","enabled"}` → 저장 후 settings 반환 |
| `GET /api/models` | `{"claude": ["opus","sonnet"], "efforts": ["low","medium","high","xhigh"], "gemini": agy models 첫 열}` (60초 캐시) |
| `GET /api/export` | `text/markdown; charset=utf-8` |

- [ ] **Step 1: 실패하는 테스트 작성** — 서버를 `port=0` 스레드로 띄우고 `tests/fakes.py`의 FakeAdapter 사용, `http.client`로 요청.

```python
def test_api_requires_token(srv): assert get(srv, "/api/state", token=None).status == 403
def test_foreign_origin_rejected(srv): assert post(srv, "/api/send", {"text": "x", "mode": "both", "answerer": None}, headers={"Origin": "http://evil.test"}).status == 403
def test_static_path_traversal_blocked(srv): assert get(srv, "/static/../server.py").status == 404
def test_send_streams_events(srv): # SSE 연결 후 send → "user", "start", "end" 이벤트 순서대로 수신
def test_state_reports_busy_and_transcript(srv): # delay 어댑터로 send → state의 busy True, utterances에 사용자 발언 → 완료 후 busy False, 답변 포함
def test_send_while_busy_409(srv)
def test_settings_persist(srv, tmp_path): # brief False 저장 → Settings.load(home).brief is False
```

- [ ] **Step 2: 실패 확인** / **Step 3: 구현** (`http.server.ThreadingHTTPServer` + `BaseHTTPRequestHandler`, 본문은 최대 1MB) / **Step 4: 통과 확인** (Expected: 7 passed)
- [ ] **Step 5: Commit** — `git commit -m "feat: local HTTP/SSE server with token check"`

---

### Task 8: 화면 (`static/`)

**Files:**
- Create: `duet/static/index.html`, `duet/static/app.js`, `duet/static/style.css`, `duet/static/marked.min.js`, `duet/static/purify.min.js`
- Create: `tests/serve_fake.py` (FakeAdapter로 `make_server`를 띄우고 주소를 출력하는 화면 확인용 스크립트. 가짜 답변에 마크다운 표, `<img src=x onerror=alert(1)>`, `<script>alert(1)</script>`를 섞고 delay 3초)

**Interfaces:**
- Consumes: Task 7 엔드포인트와 Task 5 이벤트 형식

화면 구성 (spec 8의 그림 그대로):
- 위: 대화 목록 드롭다운(새 대화 포함), [연결 관리], [내보내기].
- 가운데 좌우 두 칸: 왼쪽 Claude(제목 옆 모델·effort 드롭다운, 5시간 한도 상태), 오른쪽 Antigravity (Gemini)(모델 드롭다운). 사용자 발언은 양쪽 모두에, 모델 발언은 자기 칸에. 말풍선마다 역할(답변/검토/반론), 상태(중단됨/오류), 사용 토큰. 진행 중엔 delta를 이어 붙이고 도구 사용 시 "🔧 Read 사용 중" 한 줄.
- 아래: 단일/동시 라디오, 단일일 때 답변 모델 드롭다운(기본 Gemini), [간결 모드] 체크(기본 켬), [서로 반론](동시 모드 직후만 활성), [중지](바쁠 때만), 입력창(Enter 보내기, Shift+Enter 줄바꿈, 한글 조합 중 Enter는 무시 — `event.isComposing`), [보내기](바쁠 때 잠금).
- [연결 관리] 창: 모델별 목록, 체크박스, `usable=false`는 회색 + "이 모드에서 사용 불가", [연구용 묶음 켜기] 버튼(Claude `plugin:research-desk:reference-lookup-hosted`, Antigravity `arxiv`,`pubmed`,`semantic-scholar` 중 목록에 있는 것).
- 마크다운 표시: `DOMPurify.sanitize(marked.parse(text))`만 사용. `innerHTML`에 다른 경로로 모델 출력을 넣지 않는다.
- 시작 시 `/api/state`로 그리고 `/api/events` 연결. 끊기면 3초 뒤 재연결하고 state를 다시 그림.

- [ ] **Step 1: 라이브러리 받기** — `marked`(UMD `marked.min.js`)와 `DOMPurify`(`purify.min.js`)의 최신 안정판을 공식 배포(npm 패키지의 dist)에서 받아 넣고, 버전을 `docs/specs/cli-findings.md` 끝에 기록.
- [ ] **Step 2: 화면 구현**
- [ ] **Step 3: 수동 확인** — `python tests/serve_fake.py` 후 출력된 주소를 브라우저에서 열고:
  - 단일 모드로 보내기 → 오른쪽에 답이 흘러나오고, 이어서 왼쪽에 검토가 뜸
  - 가짜 답변의 `<img onerror>`·`<script>` → 경고창이 뜨지 않음, 표는 표로 보임
  - 한글 입력 중 Enter → 조합만 끝나고 전송되지 않음
  - 진행 중 새로고침 → 기존 발언과 "진행 중" 상태 복원, 이후 출력 계속
- [ ] **Step 4: Commit** — `git commit -m "feat: two-pane browser UI"`

---

### Task 9: 실행 진입점 + 실제 CLI로 끝까지 확인

**Files:**
- Create: `duet/__main__.py`, `README.md`

**Interfaces:**
- Consumes: `make_server` (Task 7), `ClaudeAdapter`, `AgyAdapter` (Task 3), `duet_home`, `Settings`
- Produces: `main(argv: list[str] | None = None) -> None`, 옵션 `--folder PATH`(기본 현재 폴더), `--port N`(기본 0 = 빈 포트), `--no-browser`

- [ ] **Step 1: 구현** — 서버 시작 후 `http://127.0.0.1:<port>/?t=<token>`을 출력하고 `webbrowser.open`. Ctrl+C로 종료 시 진행 중 프로세스 중지.
- [ ] **Step 2: 설치 확인** — Run: `pip install -e .` 후 `duet --no-browser` / Expected: 주소 한 줄 출력, 그 주소로 화면이 열리고 빈 대화가 보임
- [ ] **Step 3: 실제 CLI 끝까지 확인 (수동)** — 연구 메모 하나가 든 빈 폴더에서 `duet`:
  1. 단일(답변 Gemini): 메모 검토 요청 → Gemini 답변(semantic-scholar 사용 흔적), Claude 검토 10줄 이내
  2. 다음 질문 → Gemini가 Claude 검토를 아는지 확인("Claude의 지적에 대해 어떻게 생각해?")
  3. 동시 모드 → 두 답 → [서로 반론]
  4. 진행 중 [중지] → 두 칸 모두 "중단됨", 프로세스가 남지 않음(작업 관리자에서 `claude`/`agy`/`node` 확인)
  5. 프로그램 종료 후 다시 실행 → 같은 대화 이어서 질문, 두 모델이 이전 내용을 기억
  6. Claude 턴 입력 토큰이 Task 1 Q3에서 잰 기준 근처인지(말풍선 토큰 표시) 확인
- [ ] **Step 4: README** — 설치(`pip install -e .`), 실행(`duet --folder <연구폴더>`), 사전 조건(`claude`·`agy` 로그인), 저장 위치(`~/.duet`)만.
- [ ] **Step 5: Commit** — `git commit -m "feat: duet entry point and README"`
