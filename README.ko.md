# Tiebreak

[English](README.md) | 한국어

Claude Code와 Antigravity를 한 창에 나란히 띄우고, 사용자까지 셋이 연구 아이디어를 함께 검토하는 Windows 앱입니다. 클로드 프로와 구글 AI 프로 구독만으로 동작합니다(API 키 불필요).

- **질문 하나, 답 둘**: 질문 아래에 Claude와 Antigravity의 답이 나란히 놓입니다. 두 모델은 서로의 발언을 항상 알고 있습니다.
- **하나가 답변**: 고른 모델이 답하고(자료 조사 포함), 다른 모델이 검토합니다.
- **함께 답변**: 두 모델이 함께 답하고, [서로 반론]으로 한 번 더 주고받을 수 있습니다.
- **빠른 응답**: 두 CLI를 켜 둔 채 대화를 이어 갑니다. 30분 동안 쓰지 않으면 끄고, 입력칸을 누르면 다시 켭니다.
- **한국어와 영어**: 화면은 한국어로 시작하고, [설정과 연결]에서 English로 바꿀 수 있습니다. 모델은 질문에 쓴 언어로 답합니다.
- **토큰 절약**: 매 턴 상대가 새로 한 말만 보냅니다. 개인 플러그인·훅·스킬을 빼고 실행하고, 짧게 답하기(기본 켬)로 답을 줄입니다.

![Tiebreak 화면: Claude의 답변과 Antigravity의 검토가 나란히 놓인 예시 대화](docs/images/screenshot.ko.png)

(직접 작성한 예시 대화입니다.)

## 준비
- Python 3.10 이상
- [Claude Code](https://claude.com/claude-code) CLI(`claude`) 로그인
- Antigravity CLI(`agy`) 로그인

## 설치와 실행
```
git clone https://github.com/jiyou0908/tiebreak.git
cd tiebreak
python -m pip install -U pip
pip install -e .
tiebreak --folder <연구 자료 폴더>
```
앱 창이 열립니다. 두 모델은 그 폴더의 파일을 읽을 수 있지만 수정하거나 명령을 실행하지는 못합니다. 앱에서 [새 대화]를 누르면 폴더를 고를 수 있습니다.

옵션: `--browser`(앱 창 대신 브라우저), `--no-browser`(주소만 출력), `--port N`.

앱 창에는 Microsoft Edge WebView2가 필요합니다. 창을 열 수 없으면 브라우저로 엽니다.

### exe 만들기
```
pip install pyinstaller
pyinstaller --noconfirm packaging/tiebreak.spec
```
다시 만들 때 `dist` 안에서 "액세스가 거부되었습니다" 오류가 나면 `dist/tiebreak` 폴더를 지우고 다시 실행하세요.

`dist/tiebreak/tiebreak.exe`를 실행합니다. `dist/tiebreak` 폴더째로 옮겨야 합니다. exe는 가장 최근 대화의 폴더에서 시작합니다.

## 커넥터(MCP)
[설정과 연결]에서 모델별로 켜고 끕니다. 많이 켤수록 메시지마다 입력 토큰이 늘어납니다.
기본으로 켜진 것: Claude `research-desk` 논문 검색, Antigravity `semantic-scholar`.
Tiebreak은 `claude`·`agy`의 전역 설정을 바꾸지 않고, 읽기만 합니다.

## Antigravity CLI가 켜지지 않을 때
`agy --version`이 오류로 끝나면 자동 업데이트가 중간에 끊겨 설치본이 깨졌을 수 있습니다. Antigravity CLI를 다시 설치하세요. Tiebreak은 이런 일을 막으려고 agy의 자동 업데이트를 끄고 실행합니다. 업데이트는 `agy update`로 합니다.

## 저장 위치
`~/.tiebreak/` (환경변수 `TIEBREAK_HOME`으로 변경). 예전 이름 duet으로 쓰던 `~/.duet`이 있으면 처음 켤 때 이 이름으로 옮깁니다.
- `conversations/<id>/transcript.jsonl`: 대화 기록 (발언마다 바로 기록)
- `settings.json`: 언어, 모델, 짧게 답하기, 켠 커넥터
- `window.json`: 창 크기와 위치
- `agy-home/`: Antigravity를 개인 설정 없이 실행하기 위한 별도 홈 폴더

## 개발
```
pip install pytest
pytest
python tests/serve_fake.py   # 가짜 모델로 화면 확인
```
설계: `docs/specs/`, 구현 계획: `docs/superpowers/plans/`, CLI 동작 확인 기록: `docs/specs/cli-findings.md`.

## 라이선스
[MIT](LICENSE)

## 포함된 외부 코드
- `tiebreak/static/PretendardVariable.woff2`: [Pretendard](https://github.com/orioncactus/pretendard), SIL OFL 1.1 (`LICENSE-Pretendard.txt`)
- `tiebreak/static/marked.umd.js` — [marked](https://github.com/markedjs/marked) 18.4.2, MIT License
- `tiebreak/static/purify.min.js` — [DOMPurify](https://github.com/cure53/DOMPurify) 3.5.1, Apache-2.0 / MPL-2.0
