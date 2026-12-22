import threading

from tiebreak.conversation import Conversation
from tiebreak.prompts import instruction, intro


def test_user_goes_to_both_model_only_to_other(tmp_path):
    c = Conversation.create(tmp_path, tmp_path)
    c.add("user", "prompt", "질문")
    c.add("gemini", "answer", "답")
    msg_c, ids_c = c.compose("claude", "역할: 검토")
    msg_g, ids_g = c.compose("gemini", "역할: 답변")
    assert "<사용자>\n질문\n</사용자>" in msg_c and "<Antigravity 답변>\n답\n</Antigravity 답변>" in msg_c
    assert msg_c.endswith("[이번 차례]\n역할: 검토") and len(ids_c) == 2
    assert "<Antigravity" not in msg_g and len(ids_g) == 1


def test_pending_kept_until_delivered(tmp_path):
    c = Conversation.create(tmp_path, tmp_path)
    c.add("user", "prompt", "A")
    _, ids = c.compose("claude", "x")
    assert "A" in c.compose("claude", "x")[0]
    c.mark_delivered("claude", ids)
    assert "[공유된 발언" not in c.compose("claude", "x")[0]


def test_items_added_after_compose_survive_delivery(tmp_path):
    c = Conversation.create(tmp_path, tmp_path)
    c.add("user", "prompt", "A")
    _, ids = c.compose("claude", "x")
    c.add("gemini", "answer", "B")
    c.mark_delivered("claude", ids)
    assert "B" in c.compose("claude", "x")[0]


def test_failed_or_stopped_not_queued(tmp_path):
    c = Conversation.create(tmp_path, tmp_path)
    c.add("gemini", "answer", "부분", status="stopped")
    c.add("gemini", "answer", "오류", status="error")
    assert "[공유된 발언" not in c.compose("claude", "x")[0]
    assert [u.status for u in c.utterances] == ["stopped", "error"]


def test_reopen_restores_state(tmp_path):
    c = Conversation.create(tmp_path, tmp_path)
    c.add("user", "prompt", "질문")
    c.set_session("claude", "S1")
    d = Conversation.open(tmp_path, c.id)
    assert [u.text for u in d.utterances] == ["질문"] and d.session_ids["claude"] == "S1"
    assert "질문" in d.compose("gemini", "x")[0] and d.cwd == tmp_path


def test_concurrent_adds_keep_unique_ids(tmp_path):
    c = Conversation.create(tmp_path, tmp_path)
    ts = [threading.Thread(target=c.add, args=(m, "answer", str(i))) for i in range(20) for m in ("claude", "gemini")]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(u.id for u in Conversation.open(tmp_path, c.id).utterances) == list(range(1, 41))


def test_list_and_export(tmp_path):
    c = Conversation.create(tmp_path, tmp_path)
    c.add("user", "prompt", "연구 질문")
    c.add("claude", "answer", "답")
    assert Conversation.list(tmp_path)[0]["title"] == "연구 질문"
    md = c.export_markdown()
    assert "## 사용자" in md and "## Claude (답변)" in md


def test_two_conversations_same_second_get_distinct_ids(tmp_path):
    assert Conversation.create(tmp_path, tmp_path).id != Conversation.create(tmp_path, tmp_path).id


def test_instruction_variants():
    assert instruction("claude", "review", brief=False).startswith("역할: 검토. 위 Antigravity 답변")
    assert "결론 먼저" in instruction("gemini", "answer", brief=True)
    assert "결론 먼저" not in instruction("gemini", "answer", brief=False)
    assert '"Claude의 2번 주장"' in instruction("gemini", "rebut", brief=True)
    assert intro("gemini").startswith("너는 Antigravity다.") and "Claude" in intro("gemini")


def test_broken_last_line_does_not_swallow_next_reply(tmp_path):
    c = Conversation.create(tmp_path, tmp_path)
    c.add("user", "prompt", "A")
    with open(c.dir / "transcript.jsonl", "a", encoding="utf-8") as f:
        f.write('{"id": 2, "speaker": "gem')  # 강제 종료로 반쯤 쓰인 줄
    d = Conversation.open(tmp_path, c.id)
    d.add("claude", "answer", "C")
    assert [u.text for u in Conversation.open(tmp_path, c.id).utterances] == ["A", "C"]


def test_full_history_lists_ok_utterances(tmp_path):
    c = Conversation.create(tmp_path, tmp_path)
    c.add("user", "prompt", "질문")
    c.add("gemini", "answer", "답")
    c.add("claude", "review", "실패", status="error")
    h = c.full_history()
    assert "<사용자>\n질문\n</사용자>" in h and "<Antigravity 답변>\n답\n</Antigravity 답변>" in h and "실패" not in h
