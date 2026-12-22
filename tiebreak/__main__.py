"""Tiebreak 실행: 로컬 서버를 켜고 앱 창(또는 브라우저)을 연다."""
from __future__ import annotations

import argparse
import sys
import threading
import webbrowser
from pathlib import Path

from .adapters import AgyAdapter, ClaudeAdapter
from .conversation import Conversation
from .server import make_server
from .settings import Settings, app_home, move_old_home


def start_folder(home: Path, frozen: bool) -> Path:
    """exe는 터미널 폴더가 없으니 가장 최근 대화의 폴더에서 시작한다."""
    if not frozen:
        return Path.cwd()
    for c in Conversation.list(home):
        try:
            cwd = Conversation.open(home, c["id"]).cwd
        except (OSError, ValueError, KeyError):
            continue
        if cwd.is_dir():
            return cwd
    return Path.home()


def say(text: str) -> None:
    if sys.stdout:  # 창으로만 실행되는 exe에는 표준 출력이 없다
        print(text, flush=True)


def main(argv: list[str] | None = None) -> None:
    move_old_home()
    home = app_home()
    tr = (lambda ko, en: en) if Settings.load(home).lang == "en" else (lambda ko, en: ko)
    ap = argparse.ArgumentParser(prog="tiebreak", description=tr("Claude + Antigravity 3인 연구 대화", "Three-way research chat with Claude and Antigravity"))
    ap.add_argument("--folder", type=Path, help=tr("두 모델이 읽을 작업 폴더 (기본: 현재 폴더)", "folder both models can read (default: current folder)"))
    ap.add_argument("--port", type=int, default=0, help=tr("포트 (기본: 빈 포트)", "port (default: any free port)"))
    ap.add_argument("--browser", action="store_true", help=tr("앱 창 대신 브라우저로 열기", "open in the browser instead of the app window"))
    ap.add_argument("--no-browser", action="store_true", help=tr("아무것도 열지 않고 주소만 출력", "only print the address"))
    args = ap.parse_args(argv)
    folder = (args.folder or start_folder(home, getattr(sys, "frozen", False))).resolve()
    if not folder.is_dir():
        ap.error(tr(f"폴더가 없습니다: {folder}", f"folder not found: {folder}"))

    settings = lambda: Settings.load(home)  # noqa: E731
    adapters = {"claude": ClaudeAdapter(folder, home, settings), "gemini": AgyAdapter(folder, home, settings)}
    server, token = make_server(home, folder, adapters, args.port)
    url = f"http://127.0.0.1:{server.server_address[1]}/?t={token}"
    serving = threading.Thread(target=server.serve_forever, daemon=True)
    serving.start()
    say(tr(f"Tiebreak 실행 중: {url}\n작업 폴더: {folder}", f"Tiebreak is running: {url}\nFolder: {folder}"))
    try:
        if not args.browser and not args.no_browser:
            try:
                from . import window
                return window.run(url, home, server.app)
            except Exception as e:  # WebView2가 없는 PC 등: 창 대신 브라우저로 계속 쓴다
                server.app.native = None
                say(tr(f"앱 창을 열 수 없어 브라우저로 엽니다: {e}", f"Could not open the app window, using the browser: {e}"))
        if not args.no_browser:
            webbrowser.open(url)
        say(tr("종료: Ctrl+C", "Press Ctrl+C to quit"))
        while serving.is_alive():
            serving.join(1)
    except KeyboardInterrupt:
        pass
    finally:
        server.app.close()
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
