"""역할 설명 문구 (spec 6.1, 6.2, 6.5). 언어별로 같은 뜻을 유지한다."""
NAMES = {"claude": "Claude", "gemini": "Antigravity"}
OTHER = {"claude": "gemini", "gemini": "claude"}
ROLES = {"ko": {"answer": "답변", "review": "검토", "rebut": "반론"},
         "en": {"answer": "answer", "review": "review", "rebut": "rebuttal"}}
WORDS = {
    "ko": {"user": "사용자", "unseen": "[공유된 발언 — 네가 아직 못 본 것]", "turn": "[이번 차례]", "history": "[지금까지의 대화 전체]",
           "title": "Tiebreak 대화", "stopped": " — 중단됨", "error": " — 오류"},
    "en": {"user": "User", "unseen": "[Shared messages you have not seen yet]", "turn": "[Your turn]", "history": "[Full conversation so far]",
           "title": "Tiebreak conversation", "stopped": " (stopped)", "error": " (error)"},
}

_INTRO = {
    "ko": ("너는 {me}다. 사용자, 그리고 {other}와 셋이서 연구 아이디어를 함께 검토하는 대화에 참여한다. "
           "다른 참여자의 발언은 [공유된 발언] 블록으로 전달된다. 파일 수정이나 명령 실행은 하지 않는다. "
           "화면이 LaTeX를 그리지 못하니 수식은 $ 기호 없이 τ = L²/(π²D)처럼 유니코드 글자로 써라."),
    "en": ("You are {me}. You are in a three-way conversation with the user and {other}, working through research ideas together. "
           "What the others say reaches you in [Shared messages] blocks. Do not edit files or run commands. "
           "The screen cannot render LaTeX, so write formulas in Unicode without $ signs, like τ = L²/(π²D)."),
}
_ROLE = {
    "ko": {
        "answer": "역할: 답변. 사용자의 마지막 요청에 답하라. 필요하면 자료를 검색하고 출처를 밝혀라.",
        "review": "역할: 검토. 위 {other} 답변의 틀린 점, 빠진 근거, 동의/반대 의견을 10줄 이내로 써라. 검색은 주장을 확인하는 데 꼭 필요할 때만 하라.",
        "rebut": "역할: 반론. 위 {other} 답변 중 동의하지 않는 부분에 근거를 들어 반론하고, 보완할 점을 제시하라.",
    },
    "en": {
        "answer": "Role: answer. Answer the user's last request. Search for sources if you need them, and cite them.",
        "review": "Role: review. In 10 lines or fewer, say what is wrong in {other}'s answer above, what evidence is missing, and where you agree or disagree. Search only when you must to check a claim.",
        "rebut": "Role: rebuttal. Argue, with evidence, against the parts of {other}'s answer above that you disagree with, and suggest what to add.",
    },
}
_BRIEF = {
    "ko": ("규칙: 결론 먼저, 인사·서론·질문 되풀이 금지. 필요한 만큼만, 표·목록 우선. 동의하는 부분은 한 줄로 묶어라. "
           "상대 발언은 다시 인용하지 말고 \"{other}의 2번 주장\"처럼 가리켜라. "
           "마지막 줄에 확인하지 못한 것이나 근거가 약한 것을 한 줄로 적어라."),
    "en": ("Rules: conclusion first; no greetings, preamble or restating the question. Only as long as needed; prefer tables and lists. "
           "Put everything you agree with on one line. Do not quote the other model; point to it, like \"{other}'s point 2\". "
           "End with one line on what you could not verify or where the evidence is weak."),
}
# 화면 언어와 질문 언어가 다를 수 있어 매 차례 붙인다
_LANGUAGE = {"ko": "사용자의 마지막 메시지에 쓰인 언어로 써라.", "en": "Write in the language of the user's last message."}


def _names(model: str) -> dict:
    return {"me": NAMES[model], "other": NAMES[OTHER[model]]}


def intro(model: str, lang: str = "ko") -> str:
    return _INTRO[lang].format(**_names(model))


def instruction(model: str, role: str, brief: bool, lang: str = "ko") -> str:
    parts = [_ROLE[lang][role]] + ([_BRIEF[lang]] if brief else []) + [_LANGUAGE[lang]]
    return "\n".join(parts).format(**_names(model))
