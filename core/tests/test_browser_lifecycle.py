"""起こした Chrome が、正常・時間切れ・失敗・停止のあとに残らないこと（docs/adr/0068）。mac・Linux だけ。

画面とサーバは、ここに置いた小さな偽物。Node・puppeteer・Chrome と、各経路の本体は本物を通す。
"""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import signal
import socketserver
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from common import CORE, check, tmp

REPO = CORE.parent
sys.path[:0] = [str(CORE), str(REPO / "src"), str(REPO / "tests"), str(REPO / "tests" / "live")]
from slidecore import browser as B  # noqa: E402
import watch  # noqa: E402

HOLD_JS = REPO / "tests" / "live" / "puppeteer_hold.cjs"
EDIT_MJS = REPO / "tests" / "live" / "open_slide_edit.mjs"


def skip() -> bool:
    if os.name == "nt":
        print("skip: Windows は未確認")
        return True
    if B.chrome(B.core_cfg())[0] is None:
        print("skip: Chrome が無い")
        return True
    missing = B.missing(B.core_cfg())
    check(not missing, "Chrome はあるのに道具が足りない: " + "・".join(missing))
    return False


def env_of(r, **extra) -> dict:
    return r.env(B.child_env(B.core_cfg()), **extra)


def preload(**extra) -> dict:
    return {"NODE_OPTIONS": f'--require="{HOLD_JS}"', **extra}


def drive(r, name: str, *args, **env) -> None:
    """このファイルの関数を別のプロセスで呼ぶ。"""
    code = (f"import sys; sys.dont_write_bytecode = True; sys.path.insert(0, {str(Path(__file__).parent)!r}); "
            f"import test_browser_lifecycle as T; T.{name}(*sys.argv[1:])")
    r.start([sys.executable, "-c", code, *args], env_of(r, **env))


def stop(r, how: str) -> None:
    """py-…は起こした Python だけ、group-… はその組全体に信号を送る（端末の Ctrl+C・端末を閉じる・外の時間切れ）。"""
    who, name = how.split("-")
    (os.kill if who == "py" else os.killpg)(r.proc.pid, getattr(signal, "SIG" + name))


STOPS = ("py-TERM", "group-TERM", "group-INT", "group-HUP")


# --- 偽の画面 ---------------------------------------------------------------------------------

EXPORT_PAGE = """<!doctype html><meta charset="utf-8"><title>deck</title>
<button onclick="document.getElementById('m').hidden=false">Download</button>
<div id="m" role="menu" hidden><div role="menuitem" tabindex="0" onclick="window.print()">Export as PDF</div></div>
<h1>page</h1>"""

EDIT_PAGE = """<!doctype html><meta charset="utf-8"><title>deck</title>
<style>aside div{width:200px;height:80px;margin:8px;border:1px solid #000}</style>
<aside>%s</aside>
<div data-notes-drawer><button>Notes</button><textarea id="t"></textarea></div>
<script>
const t = document.getElementById('t'), b = document.querySelector('[data-notes-drawer] > button');
t.onblur = () => fetch('/note', {method: 'POST', body: t.value}).then(() => { b.textContent = 'Saved'; });
let from = null;
for (const d of document.querySelectorAll('aside div')) {
  d.onmousedown = () => { from = d.dataset.n; };
  d.onmouseup = () => { if (from && from !== d.dataset.n) fetch('/order', {method: 'POST'}); from = null; };
}
</script>""" % "".join(f'<div role="button" aria-label="Go to page {n}" data-n="{n}">{n}</div>' for n in range(1, 5))


class Fake:
    """1 つの HTML を返す偽の画面。ノートと並び替えは index に書く。"""

    def __init__(self, body: str, index: Path | None = None) -> None:
        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(body.encode("utf-8"))

            def do_POST(self):
                sent = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8")
                if index is not None:
                    text = index.read_text(encoding="utf-8")
                    text = (f"// {sent}\n{text}" if self.path == "/note"
                            else text.replace("[A, B, C, D]", "[A, C, D, B]"))
                    index.write_text(text, encoding="utf-8")
                self.send_response(204)
                self.end_headers()

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@contextlib.contextmanager
def dead_url():
    """開けない URL。空きの口で待ち受けて、受けた接続をすぐ閉じる（ほかの誰もこの口を使えない）。

    bind だけして listen しない口は、macOS では拒否されずに接続が時間切れになる。
    """
    class Hangup(socketserver.BaseRequestHandler):
        def handle(self):
            pass

    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), Hangup) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield f"http://127.0.0.1:{server.server_address[1]}"
        finally:
            server.shutdown()


# --- (c) 書き出し -----------------------------------------------------------------------------

def export(url: str, out: str, short: str = "") -> None:
    """本物の export-open-slide。作業場所の写しと開発サーバだけを偽物にする。short は Chrome が起きたあとの締め切り。"""
    from slidecore import open_slide_export as X
    Path(out).mkdir()
    core = Path(out) / "core.json"
    core.write_text(json.dumps({"version": X.VERIFIED}), encoding="utf-8")
    X.WS.check = lambda ws, deck: (Path(out), core, B.node(B.core_cfg())[0])
    X.copy_workspace = lambda run, *a: run.scratch
    X.start_server = lambda *a: url + "/"
    if short:
        real = X.start_chrome

        def start_chrome(run, chrome):
            endpoint = real(run, chrome)
            run.deadline = time.monotonic() + float(short)
            return endpoint
        X.start_chrome = start_chrome
    sys.exit(X.main(["--workspace", out, "--deck", "demo", "--out", out, "--format", "pdf"]))


def t_export_normal():
    """書き出し: 正常に終わると Chrome もプロファイルも残らない"""
    if skip():
        return
    page = Fake(EXPORT_PAGE)
    try:
        with watch.run() as r:
            drive(r, "export", page.url, str(r.root / "out"))
            check(r.finish() == 0 and (r.root / "out" / "demo.pdf").stat().st_size > 1000, r.said())
    finally:
        page.close()


def t_export_timeout():
    """書き出し: 呼び側（Python の締め切り）が書き出しの node を止めても、Chrome もプロファイルも残らない"""
    if skip():
        return
    page = Fake(EXPORT_PAGE)
    try:
        with watch.run() as r:
            drive(r, "export", page.url, str(r.root / "out"), "3", **preload(QS_TEST_HOLD=str(r.root / "hold")))
            check(r.finish() == 1 and "NG: 時間切れ（" in r.said(), r.said())      # node の側の時間切れは「書き出せなかった」になる
    finally:
        page.close()


def t_export_exception():
    """書き出し: 画面につながらず失敗しても、Chrome もプロファイルも残らない"""
    if skip():
        return
    with dead_url() as url, watch.run() as r:
        drive(r, "export", url, str(r.root / "out"))
        check(r.finish() == 1 and "書き出せなかった" in r.said(), r.said())


def t_export_stopped():
    """書き出し: SIGTERM で止めても、Chrome もプロファイルも残らない"""
    if skip():
        return
    page = Fake(EXPORT_PAGE)
    try:
        with watch.run() as r:
            drive(r, "export", page.url, str(r.root / "out"), **preload(QS_TEST_HOLD=str(r.root / "hold")))
            r.until("書き出しの途中", lambda: (r.root / "hold").exists() and r.chrome_up())
            stop(r, "py-TERM")
            check(r.finish() != 0, r.said())
    finally:
        page.close()


# --- (b) 組み立てと検査（engine.mjs） ------------------------------------------------------------

def build(deck: str, out: str, fmt: str, timeout: str = "") -> None:
    """本物の `slide.py build`。timeout は render.TIMEOUT（呼び側の締め切り）。"""
    import runpy
    from slidecore import render
    if timeout:
        render.TIMEOUT = float(timeout)
    sys.argv = ["slide.py", "build", str(REPO / "samples" / "decks" / deck), "--out", out, "--format", fmt]
    runpy.run_path(str(REPO / "skills" / "quick-slide" / "scripts" / "slide.py"), run_name="__main__")


def t_watch_finds_nested_leftovers():
    """見張りの道具は、入れ子に残した一時フォルダと QUICK_SLIDE_HOME の下のプロファイルを見つける"""
    if os.name == "nt":
        print("skip: Windows は未確認")
        return
    for nested in ("t/quick-slide-tests.x/tmp/qs-open-slide-export-x", "h/a/b/puppeteer_dev_chrome_profile-x"):
        with watch.run() as r:
            r.start([sys.executable, "-c", f"import os; os.makedirs({str(r.root / nested)!r})"], r.env())
            try:
                r.finish(chrome=False)
            except AssertionError as e:
                check("一時フォルダが残った" in str(e), str(e))
            else:
                check(False, f"見逃した: {nested}")


def t_engine_normal():
    """組み立て: 正常に終わると Chrome もプロファイルも残らない"""
    if skip():
        return
    with watch.run() as r:
        drive(r, "build", "meeting", str(r.root / "out"), "pdf")
        check(r.finish() == 0 and (r.root / "out" / "deck.pdf").is_file(), r.said())


def t_engine_timeout():
    """組み立て: 呼び側の時間切れ（render.TIMEOUT）でも、Chrome もプロファイルも残らない"""
    if skip():
        return
    with watch.run() as r:
        drive(r, "build", "meeting", str(r.root / "out"), "pdf", "3", **preload(QS_TEST_HOLD=str(r.root / "hold")))
        check(r.finish() == 1 and "秒で終わらない" in r.said(), r.said())


def t_engine_exception():
    """組み立て: PDF を書けずに失敗しても、Chrome もプロファイルも残らない"""
    if skip():
        return
    with watch.run() as r:
        drive(r, "build", "meeting", str(r.root / "out"), "pdf", **preload(QS_TEST_FAULT="pdf-path"))
        check(r.finish() != 0 and "Chrome の処理に失敗した" in r.said(), r.said())


def t_engine_stopped():
    """組み立て: 信号で止めても（単体・組）、Chrome もプロファイルも残らない"""
    if skip():
        return
    for how in STOPS:
        with watch.run() as r:
            drive(r, "build", "meeting", str(r.root / "out"), "pdf", **preload(QS_TEST_HOLD=str(r.root / "hold")))
            r.until("組み立ての途中", lambda: (r.root / "hold").exists() and r.chrome_up())
            stop(r, how)
            check(r.finish() != 0, f"{how}\n{r.said()}")


def t_render_drains():
    """組み立ての子が、進みと stderr を大量に出したまま固まっても、時間切れで戻る"""
    from slidecore import render
    render.TIMEOUT = 2
    noisy = ("import sys, time\n"
             "for i in range(20000):\n    print('x' * 100); print('e' * 100, file=sys.stderr)\n"
             "sys.stdout.flush(); time.sleep(60)")
    started = time.monotonic()
    try:
        render._node([sys.executable, "-c", noisy], dict(os.environ))
    except render.RenderError as e:
        check("秒で終わらない" in str(e) and time.monotonic() - started < 30, str(e))
    else:
        check(False, "時間切れにならない")


def t_stop_keeps_ignored_hangup():
    """合図の差し込みは既定のときだけ。nohup の無視（SIGHUP）は変えず、終わったら元に戻す"""
    if os.name == "nt":
        print("skip: Windows は未確認")
        return
    from slidecore import oscompat as OS
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    signal.signal(signal.SIGTERM, signal.SIG_DFL)
    restore = OS.exit_on_stop()
    check(signal.getsignal(signal.SIGHUP) == signal.SIG_IGN and signal.getsignal(signal.SIGTERM) != signal.SIG_DFL, "差し方が違う")
    restore()
    check(signal.getsignal(signal.SIGTERM) == signal.SIG_DFL, "戻らない")


def straggler(holds_stdout: bool) -> None:
    """engine の代わりの親が先に終わり、同じ組の孫だけが残る。_node は戻るときに孫を残さない。"""
    if os.name == "nt":
        print("skip: Windows は未確認")
        return
    from slidecore import oscompat as OS
    from slidecore import render
    render.TIMEOUT = 3
    note = tmp() / "pid"
    out = "" if holds_stdout else ", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL"
    parent = ("import subprocess, sys\n"
              f"p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(40)']{out})\n"
              f"open({str(note)!r}, 'w').write(str(p.pid))")
    pid = None
    try:
        started = time.monotonic()
        with contextlib.suppress(render.RenderError):
            render._node([sys.executable, "-c", parent], dict(os.environ))
        took = time.monotonic() - started
        pid = int(note.read_text(encoding="utf-8"))
        deadline = time.monotonic() + 5
        while OS.pid_alive(pid) and time.monotonic() < deadline:
            time.sleep(0.1)
        check(took < 25, f"戻らない: {took:.0f} 秒")
        check(not OS.pid_alive(pid), "孫が残った")
    finally:
        if pid and OS.pid_alive(pid):
            os.kill(pid, signal.SIGKILL)          # この試験が起こした孫


def t_render_straggler_holding_stdout():
    """組み立て: 親が先に終わり、孫が stdout を握ったままでも、時間切れで戻って孫を残さない"""
    straggler(True)


def t_render_straggler_silent():
    """組み立て: 親が先に終わり、stdout を握らない孫も残さない"""
    straggler(False)


# --- (e) 動画 ---------------------------------------------------------------------------------

def video(html: str, out: str, seconds: str) -> None:
    """本物の `motion_slide.py video`。"""
    if os.environ.get("QS_TEST_BIN"):
        os.environ["PATH"] = os.environ["QS_TEST_BIN"] + os.pathsep + os.environ["PATH"]
    sys.path.insert(0, str(REPO / "skills" / "motion-slide" / "scripts"))
    import video as V
    sys.exit(V.main([html, "--out", out, "--seconds", seconds]))


def built_deck() -> str:
    """録画する deck.html。組み立ては見張りの外で済ませる（組み立ての Chrome を、録画の Chrome と取り違えない）。"""
    out = tmp() / "deck"
    subprocess.run([sys.executable, str(REPO / "skills" / "motion-slide" / "scripts" / "motion_slide.py"), "build",
                    str(REPO / "samples" / "decks" / "steps"), "--out", str(out), "--format", "png"],
                   check=True, stdout=subprocess.DEVNULL, timeout=300, env=B.child_env(B.core_cfg()))
    return str(out / "deck.html")


def film(r, seconds: str, **env) -> None:
    drive(r, "video", built_deck(), str(r.root / "out.mp4"), seconds, **env)


def need_ffmpeg() -> None:
    check(shutil.which("ffmpeg"), "ffmpeg が無い（動画の試験を流せない）")


def recording(r) -> bool:
    """録画の node（record.mjs）の下に、この回の Chrome と ffmpeg がそろっているか。"""
    rows = r.alive()
    nodes = {p["pid"] for p in rows if "record.mjs" in p["cmd"]}
    mine = [p for p in rows if p["ppid"] in nodes]
    return any(r._is_chrome(p["cmd"]) for p in mine) and any(Path(p["cmd"].split()[0]).name == "ffmpeg" for p in mine)


def t_video_normal():
    """動画: 撮り終えると Chrome もプロファイルも残らない"""
    if skip():
        return
    need_ffmpeg()
    with watch.run() as r:
        film(r, "1")
        check(r.finish(300) == 0 and (r.root / "out.mp4").is_file(), r.said())


def t_video_timeout():
    """動画: ページを開く時間切れでも、Chrome もプロファイルも残らない"""
    if skip():
        return
    need_ffmpeg()
    with watch.run() as r:
        film(r, "1", **preload(QS_TEST_FAULT="goto-timeout"))
        check(r.finish(300) == 1 and "TimeoutError" in r.said(), r.said())


def t_video_exception():
    """動画: ffmpeg が失敗しても、Chrome もプロファイルも残らない"""
    if skip():
        return
    need_ffmpeg()
    with watch.run() as r:
        fake = r.root / "bin" / "ffmpeg"
        fake.parent.mkdir()
        fake.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        fake.chmod(0o755)
        film(r, "1", QS_TEST_BIN=str(fake.parent))
        check(r.finish(300) == 1 and "ffmpeg が 1 で終わった" in r.said(), r.said())


def t_video_stopped():
    """動画（video）: 信号で止めると（単体・組）、録画ごと止まって Chrome もプロファイルも残らない"""
    if skip():
        return
    need_ffmpeg()
    for how in STOPS:
        with watch.run() as r:
            film(r, "60")
            r.until("録画の途中", lambda: recording(r), 200)
            stop(r, how)
            check(r.finish() != 0, f"{how}\n{r.said()}")


def t_build_video_stopped():
    """動画（build の mp4）: 信号で止めると（単体・組）、録画ごと止まって Chrome もプロファイルも残らない"""
    if skip():
        return
    need_ffmpeg()
    for how in STOPS:
        with watch.run() as r:
            drive(r, "build", "steps", str(r.root / "out"), "mp4")
            r.until("録画の途中", lambda: recording(r), 200)          # 組み立ての Chrome では満たさない
            stop(r, how)
            check(r.finish() != 0, f"{how}\n{r.said()}")


# --- (d) 図解の検査 ---------------------------------------------------------------------------

def inspect_deck(url: str, out: str, page_seconds: str = "", silence: str = "") -> None:
    """本物の `open-slide-check`。page_seconds は 1 ページの締め切り、silence は呼び側が無応答を待つ秒数。"""
    from slidecore import open_slide_check as C
    if page_seconds:
        C.PAGE_TIMEOUT = float(page_seconds)
    if silence:
        C.SPARE_TIMEOUT = float(silence) - C.PAGE_TIMEOUT
    sys.exit(C.main(["demo", "--url", url, "--out", out]))


def checked(page, *limits: str, expect: str) -> None:
    import test_open_slide_check as T
    with T.site({"demo": [page]}) as s, watch.run() as r:
        drive(r, "inspect_deck", s.url, str(r.root / "out"), *limits)
        check(r.finish() == 0 and expect in r.said(), r.said())


def t_check_normal():
    """図解の検査: 正常に終わると Chrome もプロファイルも残らない"""
    if not skip():
        checked("<p style='font-size:40px'>ok</p>", expect="指摘")


def t_check_page_timeout():
    """図解の検査: ページの時間切れでも、Chrome もプロファイルも残らない"""
    if not skip():
        checked("<script>for(;;){}</script>", "3", expect="時間内に測り終わりません")


def t_check_caller_timeout():
    """図解の検査: 呼び側が無応答で打ち切っても、Chrome もプロファイルも残らない"""
    if not skip():
        checked("<script>for(;;){}</script>", "", "5", expect="時間内に応答がありません")


def t_check_exception():
    """図解の検査: ページの描画の失敗でも、Chrome もプロファイルも残らない"""
    if not skip():
        checked(("missing", "試験の失敗"), expect="試験の失敗")


# --- (f) 画面の操作の試験 ----------------------------------------------------------------------

def edit(url: str, index: str, seconds: str) -> None:
    """test_open_slide_export_e2e の run_cmd を、そのまま通す。"""
    import test_open_slide_export_e2e as E
    case = E.OpenSlideExportEndToEndTests("run_cmd")
    case.tmp = Path(index).parent
    print(case.run_cmd(["node", EDIT_MJS, f"{url}/s/demo", index, "note"], env=dict(os.environ), timeout=float(seconds)))


def index_in(r) -> Path:
    index = r.root / "index.tsx"
    index.write_text("export default [A, B, C, D] satisfies Page[];\n", encoding="utf-8")
    return index


def t_edit_normal():
    """画面の操作: 正常に終わると Chrome もプロファイルも残らない"""
    if skip():
        return
    with watch.run() as r:
        index = index_in(r)
        page = Fake(EDIT_PAGE, index)
        try:
            drive(r, "edit", page.url, str(index), "100")
            check(r.finish() == 0 and "after=A,C,D,B" in r.said(), r.said())
        finally:
            page.close()


def edit_fails(index_name: str, seconds: str, expect: str, page: str = EDIT_PAGE) -> None:
    with watch.run() as r:
        index = index_in(r)
        fake = Fake(page, index if index_name == "index.tsx" else None)
        try:
            drive(r, "edit", fake.url, str(r.root / index_name), seconds)
            check(r.finish() == 1 and expect in r.said(), r.said())
        finally:
            fake.close()


def t_edit_timeout():
    """画面の操作: 要素が出ないまま待ち切れても、Chrome もプロファイルも残らない"""
    if not skip():
        edit_fails("index.tsx", "100", "TimeoutError", "<p>empty</p>")


def t_edit_caller_timeout():
    """画面の操作: run_cmd の時間切れでも、Chrome もプロファイルも残らない"""
    if not skip():
        edit_fails("index.tsx", "5", "TimeoutExpired", "<p>empty</p>")


def t_edit_exception():
    """画面の操作: 資料が読めず失敗しても、Chrome もプロファイルも残らない"""
    if not skip():
        edit_fails("no-such.tsx", "100", "ENOENT")


def t_cli_run_restores_handlers():
    """cli.run は、差した合図の扱いを戻して返る"""
    if os.name == "nt":
        print("skip: Windows は未確認")
        return
    from slidecore import cli
    mine = lambda *a: None          # noqa: E731
    signal.signal(signal.SIGTERM, mine)
    signal.signal(signal.SIGHUP, signal.SIG_DFL)
    with contextlib.suppress(SystemExit):
        cli.run("html-slide", ["--help"])
    check(signal.getsignal(signal.SIGTERM) is mine and signal.getsignal(signal.SIGHUP) == signal.SIG_DFL, "戻らない")


# --- 停止の途中の合図 -------------------------------------------------------------------------

# SIGTERM を受けたら目印を書き、少し（猶予より短く）かかって終わる子。引数は目印を置くフォルダ
SLOW = """import os, signal, sys, time
def term(*a):
    open(sys.argv[1] + '/stopping', 'w').close()
    time.sleep(3)
    os._exit(0)
signal.signal(signal.SIGTERM, term)
with open(sys.argv[1] + '/pid.tmp', 'w') as f:
    f.write(str(os.getpgrp()))
os.replace(sys.argv[1] + '/pid.tmp', sys.argv[1] + '/pid')
time.sleep(40)
"""
# SLOW を同じ組の孫として起こす親。stay なら残る（SIGTERM ですぐ終わる）、そうでなければ先に終わる
PARENT = """import os, subprocess, sys, time
subprocess.Popen([sys.executable, '-c', sys.argv[2], sys.argv[1]], stdin=subprocess.DEVNULL,
                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
while not os.path.exists(sys.argv[1] + '/pid'):
    time.sleep(0.02)
if sys.argv[3] == 'stay':
    time.sleep(40)
"""


def group_of(root: str) -> int:
    return int((Path(root) / "pid").read_text(encoding="utf-8"))


def sweep(root: str) -> None:
    """この試験が起こした組が残っていたら止める。"""
    from slidecore import oscompat as OS
    if (Path(root) / "pid").exists() and OS.group_alive(group_of(root)):
        os.killpg(group_of(root), signal.SIGKILL)


def interrupted(root: str, path: str) -> None:
    """停止の途中で合図を受け、KeyboardInterrupt を捕まえて生き続ける。その時点で組は空。"""
    from slidecore import oscompat as OS
    from slidecore import render
    node = [sys.executable, "-c", PARENT, root, SLOW]
    render.TIMEOUT = 2 if path == "timer" else 60
    try:
        try:
            if path == "run_group":
                OS.run_group([sys.executable, "-c", SLOW, root], timeout=2, grace=10)
            else:
                render._node([*node, "stay" if path == "timer" else "leave"], dict(os.environ))
        except KeyboardInterrupt:
            sys.exit(3 if OS.group_alive(group_of(root)) else 0)          # 待たずに見る
        sys.exit(4)
    finally:
        sweep(root)


def signalled(path: str) -> None:
    if os.name == "nt":
        print("skip: Windows は未確認")
        return
    with watch.run() as r:
        drive(r, "interrupted", str(r.root), path)
        r.until("停止の開始", lambda: (r.root / "stopping").exists())
        for _ in range(2):
            time.sleep(0.4)
            with contextlib.suppress(ProcessLookupError):      # 先に終わっていれば、終了コードで分かる
                os.kill(r.proc.pid, signal.SIGINT)
        check(r.finish(chrome=False) == 0, r.said())


def t_interrupt_run_group():
    """run_group: 停止中に Ctrl+C が 2 回来ても、組を空にしてから中断する"""
    signalled("run_group")


def t_interrupt_render():
    """組み立て: 停止中に Ctrl+C が 2 回来ても、組を空にしてから中断する"""
    signalled("body")


def t_interrupt_render_timer():
    """組み立て: タイマーの停止を待つ間に Ctrl+C が 2 回来ても、組を空にしてから中断する"""
    signalled("timer")


def failing_stop(root: str, path: str) -> None:
    """停止が 1 回目だけ例外になる。"""
    from slidecore import oscompat as OS
    from slidecore import render
    real_stop, real_end, ended = OS.stop_group, OS.end_group, []

    def once(proc, **kw):
        OS.stop_group = real_stop
        raise RuntimeError("stop failed")

    def end(proc):
        ended.append(proc)
        real_end(proc)

    OS.stop_group, OS.end_group = once, end
    try:
        if path == "timer":                  # 親は時間切れの後に自分で終わり、孫が残る。後片付けがもう一度止める
            render.TIMEOUT = 1
            parent = PARENT + "time.sleep(3)\n"
            with contextlib.suppress(render.RenderError):
                render._node([sys.executable, "-c", parent, root, SLOW, "leave"], dict(os.environ))
            sys.exit(3 if OS.group_alive(group_of(root)) else 0)
        try:
            if path == "run_group":
                OS.run_group([sys.executable, "-c", "pass"])
            else:
                render._node([sys.executable, "-c", "pass"], dict(os.environ))
        except Exception as e:          # noqa: BLE001 - 型は経路ごとに違う
            sys.exit(0 if ended and "stop failed" in str(e) else 3)
        sys.exit(4)
    finally:
        sweep(root)


def t_stop_failure():
    """停止が失敗しても end_group は呼ぶ。タイマーの停止が失敗したら、後片付けがもう一度止める"""
    if os.name == "nt":
        print("skip: Windows は未確認")
        return
    failed = []
    for path in ("run_group", "body", "timer"):
        with watch.run() as r:
            drive(r, "failing_stop", str(r.root), path)
            if (rc := r.finish(chrome=False)) != 0:
                failed.append(f"{path} rc={rc}\n{r.said()[-600:]}")
    check(not failed, "\n".join(failed))


def t_hold_signals():
    """停止中の保留: 終わってから 1 つ送り直す（SIGTERM を優先）。無視と、Python の外の処理には触らない"""
    if os.name == "nt":
        print("skip: Windows は未確認")
        return
    from slidecore import oscompat as OS
    got: list[int] = []
    mine = lambda signum, frame: got.append(signum)          # noqa: E731
    signal.signal(signal.SIGTERM, mine)
    signal.signal(signal.SIGINT, mine)
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    with OS.hold_signals():
        check(signal.getsignal(signal.SIGHUP) == signal.SIG_IGN, "無視を変えた")
        signal.raise_signal(signal.SIGINT)
        signal.raise_signal(signal.SIGTERM)
        check(not got, "保留していない")
    check(got == [signal.SIGTERM], f"送り直しが違う: {got}")
    check(signal.getsignal(signal.SIGTERM) is mine and signal.getsignal(signal.SIGINT) is mine, "戻らない")

    real = signal.getsignal
    signal.getsignal = lambda s: None if s == signal.SIGTERM else real(s)
    try:
        with OS.hold_signals():
            check(real(signal.SIGTERM) is mine, "保留が、分からない処理を上書きした")
        restore = OS.exit_on_stop(always=("SIGTERM",))
        check(real(signal.SIGTERM) is mine, "exit_on_stop が、分からない処理を上書きした")
        restore()
    finally:
        signal.getsignal = real

    other: list[BaseException] = []

    def elsewhere():
        try:
            with OS.hold_signals():
                pass
        except BaseException as e:          # noqa: BLE001
            other.append(e)

    t = threading.Thread(target=elsewhere)
    t.start(), t.join()
    check(not other, str(other))


# --- 止められなかったとき ---------------------------------------------------------------------

SLEEPER = """import os, sys, time
with open(sys.argv[1] + '/pid.tmp', 'w') as f:
    f.write(str(os.getpgrp()))
os.replace(sys.argv[1] + '/pid.tmp', sys.argv[1] + '/pid')
time.sleep(40)
"""


def unstoppable(root: str, path: str) -> None:
    """`stop_group` が False を返し、子は生きたまま。失敗が呼び側に届き、固まらない。"""
    from slidecore import oscompat as OS
    from slidecore import render
    OS.stop_group = lambda proc, **kw: False
    leftover = [sys.executable, "-c", PARENT, root, SLEEPER, "leave"]          # 親は終わり、孫が残る
    live = [sys.executable, "-c", SLEEPER, root]                               # 子が生きたまま
    started = time.monotonic()
    caught: BaseException | None = None
    try:
        try:
            if path == "run_group":
                OS.run_group(leftover)
            elif path == "run_group_timeout":
                OS.run_group(live, timeout=2)
            elif path == "body":
                render._node(leftover, dict(os.environ))
            else:
                render.TIMEOUT = 2
                render._node(live, dict(os.environ))
        except Exception as e:                  # noqa: BLE001
            caught = e
        took = time.monotonic() - started
        alive = OS.group_alive(group_of(root))
        print(path, type(caught).__name__, caught, f"{took:.1f}s alive={alive}")
        if path == "run_group_timeout":
            told = isinstance(caught, subprocess.TimeoutExpired)          # 元の例外を隠さない
        elif path == "timer":
            told = isinstance(caught, render.RenderError) and "秒で終わらない" in str(caught)
        else:
            told = caught is not None and "止められなかった" in str(caught)
        sys.exit(0 if told and alive and took < 15 else 3)
    finally:
        sweep(root)


def t_stop_returns_false():
    """止められなかったら呼び側に伝える。時間切れは元の例外のまま stderr に書き、固まらない"""
    if os.name == "nt":
        print("skip: Windows は未確認")
        return
    failed = []
    for path in ("run_group", "run_group_timeout", "body", "timer"):
        with watch.run() as r:
            drive(r, "unstoppable", str(r.root), path)
            rc = r.finish(90, chrome=False)
            if rc != 0:
                failed.append(f"{path} rc={rc}\n{r.said()[-500:]}")
            elif path in ("run_group_timeout", "timer") and "止められなかった" not in r.said():
                failed.append(f"{path}: stderr に出ていない\n{r.said()[-500:]}")
    check(not failed, "\n".join(failed))


def jobless_windows(path: str) -> None:
    """Windows を模擬する。Job が無く子が終わっていれば、taskkill を送らない（実行はしない・記録だけ）。"""
    from slidecore import oscompat as OS
    from slidecore import render
    real_popen, real_run, sent = OS.popen_group, subprocess.run, []

    def run(cmd, **kw):
        if cmd[0] == "taskkill":
            sent.append(cmd)
            return subprocess.CompletedProcess(cmd, 0)
        return real_run(cmd, **kw)

    def popen(cmd, **kw):
        proc = real_popen(cmd, **kw)          # 起こすのは今の OS のまま。止める所から Windows にする
        OS.WINDOWS, OS.group_kwargs, subprocess.run = True, dict, run
        return proc

    OS.popen_group = popen
    if path == "run_group":
        OS.run_group([sys.executable, "-c", "pass"])
    else:
        render._node([sys.executable, "-c", "pass"], dict(os.environ))
    print(sent)
    sys.exit(3 if sent else 0)


def t_no_taskkill_for_finished_pid():
    """Windows（模擬）: Job が無く終わった子の PID には taskkill を送らない"""
    if os.name == "nt":
        print("skip: 模擬は mac・Linux で流す")
        return
    failed = []
    for path in ("run_group", "node"):
        with watch.run() as r:
            drive(r, "jobless_windows", path)
            if (rc := r.finish(chrome=False)) != 0:
                failed.append(f"{path} rc={rc}\n{r.said()[-500:]}")
            elif "NG" in r.said():
                failed.append(f"{path}: 正常終了で NG が出た\n{r.said()[-500:]}")
    check(not failed, "\n".join(failed))


# SLEEPER を同じ組の孫として起こし、自分は先に終わる親。孫は親の stdout・stderr を受け継いで握る
HOLDER = """import os, subprocess, sys, time
subprocess.Popen([sys.executable, '-c', sys.argv[2], sys.argv[1]], stdin=subprocess.DEVNULL)
while not os.path.exists(sys.argv[1] + '/pid'):
    time.sleep(0.02)
"""


def jobless_holder(root: str, path: str) -> None:
    """Windows を模擬する: Job が無く、親は終わり、孫が出力の口を握って生きている。

    "told" は停止が「止まった」と答える形（親が生きていて taskkill が効いたが、先に切れた孫が残った）。
    """
    from slidecore import oscompat as OS
    from slidecore import render
    real = (OS.popen_group, subprocess.run, OS.WINDOWS, OS.group_kwargs)
    sent = []

    def run(cmd, **kw):
        if cmd[0] == "taskkill":
            sent.append(cmd)
            return subprocess.CompletedProcess(cmd, 0)
        return real[1](cmd, **kw)

    def popen(cmd, **kw):
        proc = real[0](cmd, **kw)
        OS.WINDOWS, OS.group_kwargs, subprocess.run = True, dict, run
        return proc

    OS.popen_group = popen
    if path == "told":
        OS.stop_group = lambda proc, **kw: True
    cmd = [sys.executable, "-c", HOLDER, root, SLEEPER]
    render.TIMEOUT = 60 if path == "node_int" else 2
    started = time.monotonic()
    caught: BaseException | None = None
    try:
        try:
            if path == "run_group":
                OS.run_group(cmd, capture_output=True, timeout=2)
            else:
                if path == "node_int":
                    threading.Timer(2, signal.raise_signal, [signal.SIGINT]).start()
                render._node(cmd, dict(os.environ))
        except BaseException as e:          # noqa: BLE001
            caught = e
        took = time.monotonic() - started
        OS.WINDOWS = real[2]          # 生存の確認は、今の OS の道で
        alive = OS.group_alive(group_of(root))
        print(path, type(caught).__name__, caught, f"{took:.1f}s alive={alive} taskkill={len(sent)}")
        if path == "run_group":
            told = isinstance(caught, subprocess.TimeoutExpired)
        elif path == "node_int":
            told = isinstance(caught, KeyboardInterrupt)
        else:
            told = isinstance(caught, render.RenderError) and "秒で終わらない" in str(caught)
        sys.exit(0 if told and alive and took < 15 and not sent else 3)
    finally:
        OS.WINDOWS = real[2]
        sweep(root)          # この試験が起こした孫


def t_jobless_holder():
    """Windows（模擬）: Job が無く孫が出力の口を握っても、時間切れ・中断で戻り、元の例外のまま「確認できない」を知らせる"""
    if os.name == "nt":
        print("skip: 模擬は mac・Linux で流す")
        return
    failed = []
    for path in ("node", "run_group", "node_int", "told"):
        with watch.run() as r:
            drive(r, "jobless_holder", str(r.root), path)
            rc = r.finish(90, chrome=False)
            if rc != 0:
                failed.append(f"{path} rc={rc}\n{r.said()[-500:]}")
            elif path != "told" and "確認できない" not in r.said():
                failed.append(f"{path}: stderr に出ていない\n{r.said()[-500:]}")
    check(not failed, "\n".join(failed))


def restoring(case: str) -> None:
    """扱いを戻している最中に別の合図が来ても、保留した合図は送り直す。"""
    from slidecore import oscompat as OS
    got: list[str] = []

    def on_term(signum, frame):
        got.append("TERM")
        raise SystemExit(7)

    def on_int(signum, frame):
        got.append("INT")
        raise KeyboardInterrupt

    handlers = {signal.SIGTERM: on_term, signal.SIGINT: on_int}
    for sig, handler in handlers.items():
        signal.signal(sig, handler)
    held, during = ((signal.SIGTERM, signal.SIGINT) if case == "term_held" else (signal.SIGINT, signal.SIGTERM))
    real, armed = signal.signal, [True]

    def spy(sig, handler):
        before = real(sig, handler)
        if armed and sig == during and handler is handlers[during]:
            armed.clear()
            signal.raise_signal(during)          # 戻した直後に届く
        return before

    signal.signal = spy
    caught: BaseException | None = None
    try:
        with OS.hold_signals():
            signal.raise_signal(held)
    except BaseException as e:          # noqa: BLE001
        caught = e
    finally:
        signal.signal = real
    restored = all(signal.getsignal(s) is h for s, h in handlers.items())
    print(got, repr(caught), restored)
    want = ["INT", "TERM"] if case == "term_held" else ["TERM", "INT"]
    sys.exit(0 if got == want and restored and isinstance(caught, SystemExit) else 3)          # 終了の指示が勝つ


def t_hold_signals_while_restoring():
    """扱いを戻す途中で合図が来ても、保留した合図を捨てない"""
    if os.name == "nt":
        print("skip: Windows は未確認")
        return
    failed = []
    for case in ("term_held", "int_held"):
        with watch.run() as r:
            drive(r, "restoring", case)
            if (rc := r.finish(chrome=False)) != 0:
                failed.append(f"{case} rc={rc}\n{r.said()[-400:]}")
    check(not failed, "\n".join(failed))
