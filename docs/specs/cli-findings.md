# CLI 확인 결과 (2026-12-16, claude 2.1.337 / agy 1.5.1, Windows 11)

모든 실험은 빈 임시 폴더에서 실행했다. 사용자 전역 설정은 읽기만 했다.

| # | 질문 | 결과 | 결정 |
|---|---|---|---|
| Q1 | `claude -p`가 인자 없이 stdin을 프롬프트로 읽는가 | 읽는다 | 메시지는 stdin으로 보낸다 |
| Q2 | `--settings`, `--mcp-config`에 파일 경로가 되는가 | 된다 | JSON은 항상 `~/.tiebreak/run/` 파일로 넘긴다 |
| Q3 | `--disable-slash-commands`의 효과 | "OK" 턴 입력 약 0.8만 → **약 0.54만 토큰**, 스킬 0개 | 사용 |
| Q4 | claude.ai 커넥터를 `--strict-mcp-config` + `--mcp-config`로 다시 넣을 수 있는가 | 로그인 없는 커넥터(PubMed `https://pubmed.mcp.claude.com/mcp`)와 research-desk는 URL만으로 연결됨. `claude mcp get`은 claude.ai 커넥터의 URL을 안 보여주므로 URL은 `claude mcp list`에서 읽는다. 로그인이 필요한 것(Google Drive 등)은 미확인 | http 커넥터는 `claude mcp list`의 URL로, stdio는 `claude mcp get`의 Command/Args로 설정 생성. 연결 실패는 실행 중 표시 |
| Q5 | `agy` stdin 입력 형식 | `-p` 없이 `--input-format stream-json --output-format stream-json`, stdin에 한 줄: `{"event":"user","message":{"role":"user","content":"<메시지>"}}`. `-p`를 같이 쓰면 오류 | 이 형식 사용. 출력은 UTF-8 |
| Q6 | `agy --mode plan`에서 검색·MCP가 되는가 | **안 맞음**: 계획 문서를 쓰고 승인을 기다릴 뿐 도구를 실행하지 않음. 반대로 모드 없이 실행하면 헤드리스에서도 `write_file`이 **허락 없이 실행됨**(파일 생성 확인), MCP는 자동 거부 | `--mode` 쓰지 않음. 대신 `--settings` 권한 규칙으로 막고 연다(Q7) |
| Q7 | 전역 설정을 안 건드리고 한 세션만 격리 | 설정 폴더 환경변수는 없음. **`USERPROFILE`·`HOME`을 `~/.tiebreak/agy-home`으로 바꾸면** 로그인은 유지(키링)되고 개인 `AGENTS.md`·스킬·훅·플러그인이 빠짐("OK" 입력 약 1.34만 → 0.96만 토큰). MCP는 `agy-home/.gemini/config/mcp_config.json`에 넣은 것만 뜸 | 아래 "agy 실행 방식" 채택 |

## agy 실행 방식 (확정)
- 환경변수 `USERPROFILE=<home>/agy-home`, `HOME=<home>/agy-home`.
- `<home>/agy-home/.gemini/config/mcp_config.json`: 사용자의 `~/.gemini/config/mcp_config.json`에서 **켠 서버 항목만** 복사(매 턴 다시 씀). 답변 역할이 아니면 `{"mcpServers":{}}`.
- `--settings <home>/run/agy-settings-<role>.json`:
  `{"permissions":{"allow":["mcp(<서버>/*)", ...],"deny":["write_file(*)","run_command(*)","command(*)","browser(*)"]}}`
- 확인: 이 설정으로 `call_mcp_tool`(semantic-scholar)·`search_web` 성공, `write_file`·`run_command`는 "Permission denied".
- agy 대화 기록도 `agy-home` 아래에 쌓인다(사용자의 평소 agy 기록과 분리).

## stream-json 모양 (녹화: `tests/fixtures/`)
- Claude: `system/init`(session_id, tools, mcp_servers) → `stream_event`(`content_block_delta` + `text_delta`) … → `assistant`(content에 `tool_use` name) → `rate_limit_event` → `result`(`result`=마지막 메시지 텍스트, `usage`, `is_error`). 도구를 쓰면 `user`(tool_result) 이벤트가 끼어든다.
- agy: `init`(conversation_id) → `step_update`(`step_type` user_input / agent_response(`text_delta`) / tool(`tool_name`), `state` ACTIVE·DONE·ERROR) → `result`(`status` SUCCESS, `response`, `usage`).
- 녹화 파일의 사용자명·경로는 `USER`로 바꿨다.

## 최종 검토 후 추가 확인 (2026-12-16)
- **Claude `-p`는 허락을 물을 수 없어 WebSearch·WebFetch·MCP 호출을 자동 거부한다**(`result.permission_denials`에 기록됨). → 답변 역할에 `--allowedTools WebSearch,WebFetch,mcp__<서버>`를 넣어 해결, 실제 호출 성공 확인. MCP 서버 이름은 `mcp__<서버>__<도구>`로 바뀌므로 Tiebreak이 넘기는 설정의 서버 이름을 `[A-Za-z0-9_-]` 외 글자를 `_`로 바꾼 이름으로 쓴다.
- **Claude `result`는 마지막 메시지의 글만 담는다**(도구 호출 전에 쓴 글이 빠짐, 실제 확인). → 저장하는 답은 흘러온 글 전체(도구 호출 사이에 빈 줄).
- **agy 권한 범주**(실행 파일 문자열에서 확인): `read_file`, `write_file`, `command`, `unsandboxed`, `url`, `mcp`. `run_workflow`는 `unsandboxed`로 거부됨을 확인. 차단 목록에 `unsandboxed(*)` 추가. 실제 점검에서 `sed_file`·`replace_file_content`·`notebook_edit` 등 편집 도구는 쓸 수 없었고 파일은 바뀌지 않았다.
