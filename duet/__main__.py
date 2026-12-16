"""duet 실행: 로컬 서버를 켜고 브라우저를 연다."""
from __future__ import annotations

import argparse
import threading
import webbrowser
from pathlib import Path

from .adapters import AgyAdapter, ClaudeAdapter
from .connectors import list_connectors
from .server import make_server
from .settings import Settings, duet_home


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="duet", description="Claude + Antigravity(Gemini) 3인 연구 대화")
    ap.add_argument("--folder", type=Path, default=Path.cwd(), help="두 모델이 읽을 작업 폴더 (기본: 현재 폴더)")
    ap.add_argument("--port", type=int, default=0, help="포트 (기본: 빈 포트)")
    ap.add_argument("--no-browser", action="store_true", help="브라우저를 자동으로 열지 않음")
    args = ap.parse_args(argv)
    folder = args.folder.resolve()
    if not folder.is_dir():
        ap.error(f"폴더가 없습니다: {folder}")

    home = duet_home()
    settings = lambda: Settings.load(home)  # noqa: E731
    adapters = {"claude": ClaudeAdapter(folder, home, settings), "gemini": AgyAdapter(folder, home, settings)}
    server, token = make_server(home, folder, adapters, args.port)
    for model in adapters:  # 첫 답변 턴이 커넥터 목록 읽기(10초 이상)를 기다리지 않도록 미리 읽어 둔다
        threading.Thread(target=list_connectors, args=(model,), daemon=True).start()

    url = f"http://127.0.0.1:{server.server_address[1]}/?t={token}"
    print(f"duet 실행 중: {url}\n작업 폴더: {folder}\n종료: Ctrl+C", flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.app.orch.stop()
        server.app.orch.wait(10)
        server.server_close()


if __name__ == "__main__":
    main()
