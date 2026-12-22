from pathlib import Path

import pytest

from tiebreak.settings import app_home, move_old_home


@pytest.fixture
def user(tmp_path, monkeypatch):
    monkeypatch.delenv("TIEBREAK_HOME", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    return tmp_path


def _old(user):
    f = user / ".duet" / "conversations" / "c1" / "transcript.jsonl"
    f.parent.mkdir(parents=True)
    f.write_text("내 대화", encoding="utf-8")


def test_old_folder_is_moved_whole(user):
    _old(user)
    move_old_home()
    assert app_home() == user / ".tiebreak" and not (user / ".duet").exists()
    assert (user / ".tiebreak/conversations/c1/transcript.jsonl").read_text(encoding="utf-8") == "내 대화"


def test_existing_new_folder_is_never_overwritten(user):
    _old(user)
    (user / ".tiebreak").mkdir()
    move_old_home()
    assert app_home() == user / ".tiebreak" and list((user / ".tiebreak").iterdir()) == []
    assert (user / ".duet/conversations/c1/transcript.jsonl").exists()


def test_failed_move_keeps_using_old_folder(user, monkeypatch):
    _old(user)

    def locked(self, target):
        raise PermissionError

    monkeypatch.setattr(Path, "rename", locked)
    move_old_home()
    assert app_home() == user / ".duet" and not (user / ".tiebreak").exists()


def test_fresh_install(user):
    move_old_home()
    assert app_home() == user / ".tiebreak"
