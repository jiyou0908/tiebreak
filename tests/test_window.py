import json
from types import SimpleNamespace as Screen

from tiebreak.__main__ import start_folder
from tiebreak.conversation import Conversation
from tiebreak.window import DEFAULT, load_geometry, on_some_screen


def test_geometry_saved_or_default(tmp_path):
    assert load_geometry(tmp_path) == DEFAULT
    f = tmp_path / "window.json"
    good = {"width": 1000, "height": 700, "x": -1200, "y": 20}
    f.write_text(json.dumps(good))
    assert load_geometry(tmp_path) == good
    for bad in ("{broken", "[]", '{"width": "넓게", "height": 700}', '{"width": 10, "height": 10}'):
        f.write_text(bad, encoding="utf-8")
        assert load_geometry(tmp_path) == DEFAULT


def test_window_must_be_on_a_connected_screen():
    main, left = Screen(x=0, y=0, width=1920, height=1080), Screen(x=-1920, y=0, width=1920, height=1080)
    geo = {"width": 1000, "height": 700, "x": -1200, "y": 20}
    assert on_some_screen(geo, [main, left]) and not on_some_screen(geo, [main])
    assert not on_some_screen(DEFAULT, [main])


def test_exe_starts_in_latest_conversation_folder(tmp_path, monkeypatch):
    home, work = tmp_path / "home", tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(tmp_path)
    assert start_folder(home, frozen=False) == tmp_path
    assert start_folder(home, frozen=True).is_dir()  # 대화가 없으면 사용자 폴더
    Conversation.create(home, work)
    assert start_folder(home, frozen=True) == work
