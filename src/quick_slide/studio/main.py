"""`slide.py screen <作業フォルダ>`: 画面を localhost で開く。"""

from __future__ import annotations

import argparse
import os
import signal
import sys
import webbrowser
from pathlib import Path

PORT = 4870


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="slide.py screen", description="資料を言葉で直す画面を localhost で開く。書き込みは作業フォルダの中だけ。止めるのは Ctrl+C")
    ap.add_argument("folder", nargs="?", default=".", help="作業フォルダ（資料のフォルダでも、いくつか入ったフォルダでもよい。既定は今いる所）")
    ap.add_argument("--port", type=int, default=PORT, help=f"番号（既定 {PORT}。埋まっていれば次の番号。0 なら空いている番号）")
    ap.add_argument("--writer", default=os.environ.get("SLIDE_WRITER") or "auto", help="文を考える手: auto（claude → codex の順にあるもの）・claude・codex・none・コマンド")
    ap.add_argument("--painter", default="", help="絵を描く手: codex・hand（注文だけを書き、描いた絵を置いてもらう）・コマンド（既定は環境変数 SLIDE_PAINTER か設定。Codex の中では hand）")
    ap.add_argument("--open", action="store_true", help="既定のブラウザで開く")
    a = ap.parse_args(argv)
    work = Path(a.folder).expanduser()
    if not work.is_dir():
        print(f"NG: フォルダが無い: {a.folder}", file=sys.stderr)
        return 2
    from .desk import Desk
    from .engine import places
    from .server import Access, serve
    try:
        access = Access(places.load_config("slide").get("screen"))
    except Exception as e:  # noqa: BLE001 - 読めない設定で、黙って開き方を変えない
        print(f"NG: 画面の設定が読めない（{places.config_path('slide')}）: {e}", file=sys.stderr)
        return 2
    desk = Desk(work, a.writer, a.painter, auto=False)          # / は一覧。資料は /slides/<名前> で開く
    try:
        srv = serve(desk, a.port, access=access)
    except OSError as e:
        print(f"NG: 画面の番号を取れない: {e}", file=sys.stderr)
        return 1
    url = f"http://localhost:{srv.server_address[1]}/"
    print(f"画面: {url}", flush=True)
    if access.hosts:
        who = f"見出し {access.header} が許した人の要求だけ" if access.header else "開ける人は絞っていない（user_header と users で絞る）"
        print(f"設定により、ほかの名前からも受ける: {'・'.join(sorted(access.hosts))}（{who}）", flush=True)
    if a.open:
        webbrowser.open(url)

    def leave(*_a) -> None:
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, leave)
    try:
        srv.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        pass
    finally:
        desk.close()
        srv.server_close()
    return 0
