"""앱 창: 로컬 서버 화면을 WebView2 창으로 연다."""
from __future__ import annotations

import json
from pathlib import Path

DEFAULT = {"width": 1280, "height": 860}
MIN_SIZE = (480, 520)


def load_geometry(home: Path) -> dict:
    try:
        raw = json.loads((home / "window.json").read_text(encoding="utf-8"))
        geo = {k: raw[k] for k in ("width", "height", "x", "y") if isinstance(raw.get(k), int)}
    except (OSError, ValueError, AttributeError):
        return dict(DEFAULT)
    if geo.get("width", 0) < MIN_SIZE[0] or geo.get("height", 0) < MIN_SIZE[1]:
        return dict(DEFAULT)
    return geo


def on_some_screen(geo: dict, screens) -> bool:
    """모니터를 뺀 뒤 창이 화면 밖에 열리지 않게, 제목 표시줄 부분이 보이는지 확인한다."""
    if "x" not in geo or "y" not in geo:
        return False
    cx, y = geo["x"] + geo["width"] // 2, geo["y"]
    return any(s.x <= cx < s.x + s.width and s.y - 10 <= y < s.y + s.height - 40 for s in screens)


class Native:
    """서버가 앱 창에 부탁하는 일: 폴더 고르기, 파일로 저장하기."""

    def __init__(self, window):
        self.window = window

    def pick_folder(self, start: str) -> str | None:
        import webview
        got = self.window.create_file_dialog(webview.FileDialog.FOLDER, directory=start)
        return got[0] if got else None

    def save_text(self, name: str, text: str) -> bool:
        import webview
        got = self.window.create_file_dialog(webview.FileDialog.SAVE, save_filename=name,
                                             file_types=("Markdown (*.md)",))
        if not got:
            return False
        Path(got if isinstance(got, str) else got[0]).write_text(text, encoding="utf-8")
        return True


def run(url: str, home: Path, app) -> None:
    """창이 닫힐 때까지 돌아오지 않는다. 메인 스레드에서 불러야 한다."""
    import webview
    geo = load_geometry(home)
    if not on_some_screen(geo, webview.screens):
        geo = {k: geo[k] for k in ("width", "height")}
    window = webview.create_window("Tiebreak", url, min_size=MIN_SIZE, text_select=True, zoomable=True, **geo)
    app.native = Native(window)
    maximized = False

    def on_max():
        nonlocal maximized
        maximized = True

    def on_restore():
        nonlocal maximized
        maximized = False

    def on_closing():
        if not maximized:
            now = {"width": window.width, "height": window.height, "x": window.x, "y": window.y}
            (home / "window.json").write_text(json.dumps(now), encoding="utf-8")

    window.events.maximized += on_max
    window.events.restored += on_restore
    window.events.closing += on_closing
    webview.start(icon=str(Path(__file__).parent / "static" / "tiebreak.ico"))
