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
    ap = argparse.ArgumentParser(prog="tiebreak", description="Claude + Antigravity 3인 연구 대화")
    ap.add_argument("--folder", type=Path, help="두 모델이 읽을 작업 폴더 (기본: 현재 폴더)")
    ap.add_argument("--port", type=int, default=0, help="포트 (기본: 빈 포트)")
    ap.add_argument("--browser", action="store_true", help="앱 창 대신 브라우저로 열기")
    ap.add_argument("--no-browser", action="store_true", help="아무것도 열지 않고 주소만 출력")
    args = ap.parse_args(argv)
    move_old_home()
    home = app_home()
    folder = (args.folder or start_folder(home, getattr(sys, "frozen", False))).resolve()
    if not folder.is_dir():
        ap.error(f"폴더가 없습니다: {folder}")

    settings = lambda: Settings.load(home)  # noqa: E731
    adapters = {"claude": ClaudeAdapter(folder, home, settings), "gemini": AgyAdapter(folder, home, settings)}
    server, token = make_server(home, folder, adapters, args.port)
    url = f"http://127.0.0.1:{server.server_address[1]}/?t={token}"
    serving = threading.Thread(target=server.serve_forever, daemon=True)
    serving.start()
    say(f"Tiebreak 실행 중: {url}\n작업 폴더: {folder}")
    try:
        if not args.browser and not args.no_browser:
            try:
                from . import window
                return window.run(url, home, server.app)
            except Exception as e:  # WebView2가 없는 PC 등: 창 대신 브라우저로 계속 쓴다
                server.app.native = None
                say(f"앱 창을 열 수 없어 브라우저로 엽니다: {e}")
        if not args.no_browser:
            webbrowser.open(url)
        say("종료: Ctrl+C")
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
