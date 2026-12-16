# duet

Claude Code와 Antigravity(Gemini)를 한 화면에 나란히 띄우고, 사용자까지 셋이 연구 아이디어를 함께 검토하는 로컬 프로그램입니다. 클로드 프로 + 구글(제미나이) 프로 구독만으로 동작합니다(API 키 불필요).

- **화면 둘, 입력창 하나**: 왼쪽 Claude, 오른쪽 Antigravity. 한 번 입력하면 두 모델이 모두 받고, 두 모델은 서로의 발언을 항상 알고 있습니다.
- **단일 출력**: 고른 모델이 답하고(자료 조사 포함), 다른 모델이 검토합니다.
- **동시 출력**: 두 모델이 함께 답하고, [서로 반론]으로 한 번 더 주고받을 수 있습니다.
- **토큰 절약**: 매 턴 상대가 새로 한 말만 보냅니다. 개인 플러그인·훅·스킬을 빼고 실행하고, 간결 모드(기본 켬)로 답을 짧게 받습니다.

## 준비
- Python 3.10 이상
- [Claude Code](https://claude.com/claude-code) CLI(`claude`) 로그인
- Antigravity CLI(`agy`) 로그인

## 설치와 실행
```
pip install -e .
duet --folder <연구 자료 폴더>
```
브라우저가 열립니다. 두 모델은 그 폴더의 파일을 읽을 수 있지만 수정하거나 명령을 실행하지는 못합니다.

옵션: `--port N`, `--no-browser`. 종료: 터미널에서 Ctrl+C.

## 커넥터(MCP)
[연결 관리]에서 모델별로 켜고 끕니다. 켠 커넥터는 답변 역할일 때만 붙습니다.
기본으로 켜진 것: Claude `research-desk` 논문 검색, Antigravity `semantic-scholar`.
duet은 `claude`·`agy`의 전역 설정을 바꾸지 않고, 읽기만 합니다.

## 저장 위치
`~/.duet/` (환경변수 `DUET_HOME`으로 변경)
- `conversations/<id>/transcript.jsonl`: 대화 기록 (발언마다 바로 기록)
- `settings.json`: 모델, 간결 모드, 켠 커넥터
- `agy-home/`: Antigravity를 개인 설정 없이 실행하기 위한 별도 홈 폴더

## 개발
```
pip install pytest
pytest
python tests/serve_fake.py   # 가짜 모델로 화면 확인
```
설계: `docs/specs/`, 구현 계획: `docs/superpowers/plans/`, CLI 동작 확인 기록: `docs/specs/cli-findings.md`.

## 포함된 외부 코드
- `duet/static/marked.umd.js` — [marked](https://github.com/markedjs/marked) 18.4.2, MIT License
- `duet/static/purify.min.js` — [DOMPurify](https://github.com/cure53/DOMPurify) 3.5.1, Apache-2.0 / MPL-2.0
