import time

import pytest

from tiebreak.conversation import Conversation
from tiebreak.events import TurnResult
from tiebreak.orchestrator import Busy, Orchestrator
from tiebreak.settings import Settings
from fakes import FakeAdapter


def _setup(tmp_path, claude=None, gemini=None):
    events = []
    ad = {"claude": claude or FakeAdapter("claude"), "gemini": gemini or FakeAdapter("gemini")}
    o = Orchestrator(Conversation.create(tmp_path, tmp_path), ad, Settings, events.append)
    return o, ad, events


def test_single_answer_then_review_and_review_reaches_answerer_next_turn(tmp_path):
    o, ad, ev = _setup(tmp_path)
    o.send("질문1", "single", "gemini")
    o.wait(5)
    (cmsg, crole, _), = ad["claude"].calls
    assert crole == "review" and "<Antigravity 답변>\ngemini-1" in cmsg and "역할: 검토" in cmsg
    o.send("질문2", "single", "gemini")
    o.wait(5)
    gmsg = ad["gemini"].calls[1][0]
    assert "<Claude 검토>\nclaude-1" in gmsg and "질문2" in gmsg
    assert [e["type"] for e in ev][:4] == ["busy", "user", "start", "delta"]


def test_both_mode_runs_two_answers_in_parallel(tmp_path):
    o, ad, _ = _setup(tmp_path, FakeAdapter("claude", delay=0.5), FakeAdapter("gemini", delay=0.5))
    t = time.time()
    o.send("질문", "both", None)
    o.wait(5)
    assert time.time() - t < 0.95
    assert ad["claude"].calls[0][1] == ad["gemini"].calls[0][1] == "answer"


def test_failed_answer_not_forwarded_and_pending_kept(tmp_path):
    g = FakeAdapter("gemini", [TurnResult("error", "", None, None, "한도 초과")])
    o, ad, ev = _setup(tmp_path, gemini=g)
    o.send("첫 질문", "single", "gemini")
    o.wait(5)
    assert ad["claude"].calls == []
    assert any(e["type"] == "end" and e["status"] == "error" and e["error"] == "한도 초과" for e in ev)
    o.send("두 번째", "single", "gemini")
    o.wait(5)
    msg = g.calls[1][0]
    assert "첫 질문" in msg and "두 번째" in msg


def test_busy_rejects_second_send(tmp_path):
    o, _, _ = _setup(tmp_path, gemini=FakeAdapter("gemini", delay=2))
    o.send("a", "single", "gemini")
    with pytest.raises(Busy):
        o.send("b", "single", "gemini")
    o.stop()
    o.wait(5)


def test_stop_marks_stopped_and_skips_review(tmp_path):
    o, ad, ev = _setup(tmp_path, gemini=FakeAdapter("gemini", delay=10))
    o.send("a", "single", "gemini")
    time.sleep(0.2)
    o.stop()
    o.wait(5)
    assert ad["claude"].calls == [] and not o.busy
    assert any(e["type"] == "end" and e["status"] == "stopped" for e in ev)
    assert ev[-1] == {"type": "busy", "value": False}


def test_session_id_saved_and_first_flag(tmp_path):
    g = FakeAdapter("gemini", [TurnResult("ok", "답", "C1", None), TurnResult("ok", "답2", "C1", None)])
    o, _, _ = _setup(tmp_path, gemini=g)
    o.send("a", "single", "gemini")
    o.wait(5)
    o.send("b", "single", "gemini")
    o.wait(5)
    assert g.calls[0][0].startswith("너는 Antigravity다.") and g.calls[0][2] is None
    assert g.calls[1][2] == "C1" and not g.calls[1][0].startswith("너는")


def test_rebut_sends_both_rebut_roles(tmp_path):
    o, ad, _ = _setup(tmp_path)
    o.send("질문", "both", None)
    o.wait(5)
    o.rebut()
    o.wait(5)
    assert ad["claude"].calls[1][1] == "rebut" and "<Antigravity 답변>" in ad["claude"].calls[1][0]


def test_invalid_mode_rejected(tmp_path):
    o, _, _ = _setup(tmp_path)
    with pytest.raises(ValueError):
        o.send("x", "single", "gpt")
    assert not o.busy


def test_lost_session_restarts_with_full_history(tmp_path):
    g = FakeAdapter("gemini", [TurnResult("ok", "첫 답", "C1", None),
                               TurnResult("error", "", None, None, "No conversation found with ID C1"),
                               TurnResult("ok", "새 답", "C2", None)])
    o, _, _ = _setup(tmp_path, gemini=g)
    o.send("첫 질문", "single", "gemini")
    o.wait(5)
    o.send("두 번째", "single", "gemini")
    o.wait(5)
    retry_msg, _, retry_sid = g.calls[2]
    assert retry_sid is None and retry_msg.startswith("너는 Antigravity다.") and "첫 질문" in retry_msg and "첫 답" in retry_msg
    assert o.conv.session_ids["gemini"] == "C2" and o.conv.utterances[-2].text == "새 답"


def test_save_failure_still_records_answer_and_ends(tmp_path):
    g = FakeAdapter("gemini", [TurnResult("ok", "답", "C1", None)])
    o, _, ev = _setup(tmp_path, gemini=g)

    def boom(*a):
        raise PermissionError("locked")
    o.conv.set_session = boom
    o.send("q", "single", "gemini")
    o.wait(5)
    assert any(u.speaker == "gemini" and u.text == "답" for u in o.conv.utterances)
    assert any(e["type"] == "end" and e["model"] == "gemini" for e in ev)
