# Tiebreak 앱 창, 속도, 화면 구현 계획

> 이 계획은 이름을 바꾸기 전에 썼다. 아래의 `duet/`, `duet.exe`, `DUET_HOME`은 지금의 `tiebreak/`, `tiebreak.exe`, `TIEBREAK_HOME`이다.

**Goal:** 모드 1을 빠르고 보기 좋은 Windows 앱 창으로 만든다.

**Architecture:** 어댑터가 CLI 프로세스를 켜 둔 채 재사용한다(`run()` 모양은 그대로라 턴 진행 코드는 거의 안 바뀐다). 화면은 질문 하나를 한 턴으로 묶어 다시 만든다. pywebview 창이 기존 로컬 서버를 연다.

**Tech Stack:** Python 3.10+, pywebview 6.2, PyInstaller, 기존 marked와 DOMPurify

**Spec:** [2026-12-22-app-window-design.md](../../specs/2026-12-22-app-window-design.md)

**실행 방법:** 이 세션에서 직접 구현(모드 1 때 사용자가 고른 방식)

## Global Constraints

- 화면과 프롬프트의 이름은 `Antigravity`, 내부 키는 `gemini` 그대로
- 라이트: 대화 화면 `#ffffff`, 사이드바 `#f4f5f6`. 나머지 토큰은 DESIGN.md
- 노란 불 = 답이 오는 중, 빨간 불 = 확인 필요. 다른 곳에 빨강과 노랑 금지
- 파일 쓰기와 명령 실행은 모든 역할에서 차단
- 모델 출력은 DOMPurify와 CSP를 거친다. 인라인 스타일과 스크립트 금지
- agy는 항상 `AGY_CLI_DISABLE_AUTO_UPDATE=true`로 실행

## Review Focus

1. 켜 둔 CLI가 쉬는 동안 죽음 → 다음 메시지에서 다시 켜고 답한다 (Task 1)
2. 답하는 중에 모델이나 커넥터를 바꿈 → 이번 턴은 그대로, 다음 턴부터 적용 (Task 1)
3. 답이 오는 중에 위로 스크롤 → 화면이 끌려 내려가지 않는다 (Task 3)
4. 창을 닫음 → claude, agy 프로세스가 남지 않는다 (Task 4)
5. 창 앱에서 CLI 실행 → 검은 콘솔 창이 뜨지 않는다 (Task 4)

### Task 1: CLI 켜 두기

**Files:** `duet/runner.py`, `duet/adapters.py`, `duet/connectors.py`, `duet/__init__.py`, `duet/prompts.py`, `tests/fake_cli.py`, `tests/test_runner.py`

**Produces:**
- `CliSession(cmd, parse_line, cwd, env=None)`: `.alive`, `.turn(line, on_event, stop, timeout=1800) -> TurnResult`, `.close()`
- 어댑터: `run(message, role, session_id, on_event, stop)` 유지, `warm(get_session_id)`, `close_idle(seconds)`, `close()`, `build_cmd(session_id)`
- `duet.NO_WINDOW`: 모든 subprocess의 `creationflags`

- [x] 테스트: 두 턴이 같은 PID에서 돈다 / 설정이 바뀌면 PID가 바뀌고 `--resume`이 붙는다 / 쉬는 동안 죽으면 다시 켠다 / 중지는 5초 안에 끝나고 프로세스가 남지 않는다 / 턴 중 비정상 종료는 stderr를 담은 오류 / `close_idle`
- [x] 구현하고 전체 테스트 통과, 커밋

### Task 2: 서버

**Files:** `duet/server.py`, `duet/orchestrator.py`, `tests/fakes.py`, `tests/test_server.py`

**Produces:**
- `App.warm()`: 시작, 대화 전환, 설정 변경, 턴 종료 뒤 자동 호출. `App.close()`
- `app.native`: `None` 또는 `pick_folder(start: str) -> str | None`, `save_text(name, text) -> bool`를 가진 객체
- `POST /api/warm` → 202. `POST /api/new {cwd?}`. `POST /api/pick-folder` → `{folder}`. `POST /api/export` → `{saved}`. `/api/state`에 `native: bool`

- [x] 테스트: 없는 폴더로 새 대화는 400 / 다른 폴더로 새 대화 / 브라우저 모드에서 pick-folder는 400 / 설정 변경과 턴 종료 뒤 warm 호출
- [x] 구현, 통과, 커밋

### Task 3: 새 화면

**Files:** `duet/static/{index.html,style.css,app.js}`, 글꼴, `tests/serve_fake.py`

- [x] 시안대로 구현: 턴 단위 배치, `requestAnimationFrame` 묶음 그리기, `content-visibility`, 끝난 문단 고정, 바닥일 때만 따라가기, 대기 메시지 하나, 진행 시간
- [x] 확인: 40번 주고받은 대화에서 조각당 16ms 이하 / 라이트, 다크, 좁은 창 / 위험한 태그 차단 / 스크롤 유지 / 커밋

### Task 4: 앱 창과 exe

**Files:** `duet/window.py`, `duet/__main__.py`, `pyproject.toml`, `packaging/`, `README.md`

**Produces:** `run_window(url, home) -> Native` 방식의 창, `duet --browser`

- [x] 테스트: 창 위치 저장값이 깨졌을 때 기본값 / exe로 켰을 때 시작 폴더 선택
- [x] 구현, exe 묶기, 실제 창에서 대화와 종료 확인, README와 기획 기록 갱신, 커밋
