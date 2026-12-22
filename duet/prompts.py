"""역할 설명 문구 (spec 6.1, 6.2, 6.5)."""
NAMES = {"claude": "Claude", "gemini": "Antigravity"}
ROLE_KO = {"answer": "답변", "review": "검토", "rebut": "반론"}
OTHER = {"claude": "gemini", "gemini": "claude"}

_INTRO = ("너는 {me}다. 사용자, 그리고 {other}와 셋이서 연구 아이디어를 함께 검토하는 대화에 참여한다. "
          "다른 참여자의 발언은 [공유된 발언] 블록으로 전달된다. 파일 수정이나 명령 실행은 하지 않는다. "
          "화면이 LaTeX를 그리지 못하니 수식은 $ 기호 없이 τ = L²/(π²D)처럼 유니코드 글자로 써라.")
_ROLE = {
    "answer": "역할: 답변. 사용자의 마지막 요청에 답하라. 필요하면 자료를 검색하고 출처를 밝혀라.",
    "review": "역할: 검토. 위 {other} 답변의 틀린 점, 빠진 근거, 동의/반대 의견을 10줄 이내로 써라. 검색은 주장을 확인하는 데 꼭 필요할 때만 하라.",
    "rebut": "역할: 반론. 위 {other} 답변 중 동의하지 않는 부분에 근거를 들어 반론하고, 보완할 점을 제시하라.",
}
_BRIEF = ("규칙: 결론 먼저, 인사·서론·질문 되풀이 금지. 필요한 만큼만, 표·목록 우선. 동의하는 부분은 한 줄로 묶어라. "
          "상대 발언은 다시 인용하지 말고 \"{other}의 2번 주장\"처럼 가리켜라. "
          "마지막 줄에 확인하지 못한 것이나 근거가 약한 것을 한 줄로 적어라.")


def _names(model: str) -> dict:
    return {"me": NAMES[model], "other": NAMES[OTHER[model]]}


def intro(model: str) -> str:
    return _INTRO.format(**_names(model))


def instruction(model: str, role: str, brief: bool) -> str:
    text = _ROLE[role].format(**_names(model))
    return f"{text}\n{_BRIEF.format(**_names(model))}" if brief else text
