"""時間切れ・例外・停止中の合図のあとに、子・孫・Chrome・一時フォルダが残らないこと（docs/adr/0068 の持ち越し）。mac・Linux だけ。

偽の子は 2 種類ある。A は子も孫も SIGTERM を無視する（停止中の合図を入れる相手）。B は子が SIGTERM で終わり、孫だけが
無視する（直接の子が終わると戻る止め方では、孫が残る）。本体は本物を通し、停止の関数は差し替えない。
停止に失敗したときの出し方を見る `t_outcome_*` だけは、`stop_group` が False を返す形にする。
数え方は tests/live/watch.py の `Run`。止めるのは、その回に起こして記録した PID だけ。
環境変数 QS_MEASURE_OUT にフォルダを渡すと、1 回ごとの数を JSON で書く。
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from common import CORE, check, tmp
import isolated

REPO = CORE.parent
sys.path[:0] = [str(CORE), str(REPO / "tests" / "live")]
from slidecore import browser as B  # noqa: E402
import watch  # noqa: E402

HOLD_JS = REPO / "tests" / "live" / "puppeteer_hold.cjs"
PROBE_TIMEOUT = 12        # puppeteer_hold の 30 秒より短く、Chrome が起きるより長い

FAKE = """#!@PYTHON@
import json, os, signal, subprocess, sys, time
D, MODE = os.environ['QS_FAKE_DIR'], os.environ['QS_FAKE_MODE']


def note(name, text=''):
    with open(os.path.join(D, name + '.tmp'), 'w') as f:
        f.write(text or str(time.time()))
    os.replace(os.path.join(D, name + '.tmp'), os.path.join(D, name))


if '--version' in sys.argv:
    print('v22.12.0')
    sys.exit(0)
ROLE = 'grand' if '--grand' in sys.argv else 'child'


def term(*_):
    note('term-' + ROLE)
    if ROLE == 'child' and MODE == 'B':
        os._exit(0)


signal.signal(signal.SIGTERM, term)
signal.alarm(60)                          # 取りこぼしても、自分で終わる
note(ROLE + '.pid', str(os.getpid()))
if ROLE == 'child':
    subprocess.Popen([sys.executable, os.path.abspath(__file__), '--grand'], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    while not os.path.exists(os.path.join(D, 'grand.pid')):
        time.sleep(0.01)
    if len(sys.argv) > 1 and sys.argv[1].endswith('open-slide-check.mjs'):
        os.makedirs(json.loads(sys.stdin.readline())['profile'], exist_ok=True)
        import threading
        threading.Thread(target=lambda: (sys.stdin.read(), note('eof')), daemon=True).start()
        note('ready')
        if os.environ.get('QS_FAKE_BROKEN'):
            print('@@ {broken', flush=True)
    note('ready')
while True:
    time.sleep(0.1)
"""


# --- 見張りと数え方 ---------------------------------------------------------------------------

def fake(folder: Path, name: str = "fake.py") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(FAKE.replace("@PYTHON@", sys.executable), encoding="utf-8")
    path.chmod(0o755)
    return path


@contextlib.contextmanager
def box():
    """1 回ぶんの使い捨ての置き場と見張り。抜けるときは、それまでに見張りが記録した PID で、コマンドラインが同じものだけを
    止める（記録するのは、起こした子の子孫と、この回だけの一時フォルダのパスを持つもの）。"""
    root = Path(tempfile.mkdtemp(prefix="q", dir="/tmp")).resolve()
    for name in ("t", "h", "c", "i", "home", "f"):
        (root / name).mkdir()
    (root / ".quick-slide-test-root").write_text("", encoding="utf-8")
    r = watch.Run(root)
    try:
        yield r
    finally:
        r._done.set()
        with r._lock:
            mine = dict(r.seen)              # ここで控える。後片付けの間に見つけた物は、足さない
        for _ in range(3):
            for row in watch._table():
                if mine.get(row["pid"]) == row["cmd"] and not row["stat"].startswith("Z"):
                    with contextlib.suppress(ProcessLookupError):
                        os.kill(row["pid"], signal.SIGKILL)
            time.sleep(0.2)
        if r.proc is not None and r.proc.poll() is None:
            r.proc.kill()
            r.proc.wait()
        shutil.rmtree(root, ignore_errors=True)


def box_env(r, mode: str = "A", **extra) -> dict:
    home = str(r.root / "home")
    base = B.child_env(B.core_cfg())
    return r.env(base, HOME=home, USERPROFILE=home, XDG_CACHE_HOME=f"{home}/cache", XDG_CONFIG_HOME=f"{home}/config",
                 XDG_DATA_HOME=f"{home}/data", CODEX_HOME=f"{home}/codex", QS_FAKE_DIR=str(r.root / "f"),
                 QS_FAKE_MODE=mode, **extra)


def drive(r, fn: str, *args, mode: str = "A", shell: bool = False, **env) -> None:
    """shell=True は sh の下で起こし、シェルから見た終了値を出力に残す。合図は Python（f/py.pid）に送る。"""
    code = (f"import os, sys; sys.dont_write_bytecode = True; sys.path.insert(0, {str(Path(__file__).parent)!r}); "
            "open(os.path.join(os.environ['QS_FAKE_DIR'], 'py.pid'), 'w').write(str(os.getpid())); "
            f"import test_stop_interrupted as T; T.{fn}(*sys.argv[1:])")
    argv = [sys.executable, "-c", code, *map(str, args)]
    if shell:
        argv = ["/bin/sh", "-c", '"$@"; echo "shell=$?"', "sh", *argv]
    r.start(argv, box_env(r, mode, **env))


def wait_for(path: Path, seconds: float = 60.0) -> None:
    deadline = time.monotonic() + seconds
    while not path.exists():
        if time.monotonic() > deadline:
            raise AssertionError(f"{path.name} が現れない")
        time.sleep(0.02)


def pid_of(r, role: str) -> int | None:
    try:
        return int((r.root / "f" / f"{role}.pid").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


FOLDERS = {"painter": (), "codex": ("t/slide-home.*", "t/slide-work.*"),
           "step": ("h/open-slide/creating-*",), "server": (), "check": ("h/open-slide-check-profiles/*",),
           "dist": ("t/open-slide-dist-*",), "export": ("t/qs-open-slide-export-*", "out/.qs-*.tmp"),
           "probe": ("t/puppeteer_dev_*",), "auth": ()}


def count(r, kind: str) -> dict:
    """残った子・孫・その他のプロセス・Chrome・フォルダ・起動の記録を、別々に数える。"""
    rows = r.alive()
    child, grand = pid_of(r, "child"), pid_of(r, "grand")
    chrome = [p for p in rows if "--user-data-dir=" in p["cmd"] or "chrome-headless-shell" in p["cmd"].split()[0]]
    known = {child, grand, *(p["pid"] for p in chrome)}
    folders = sorted({str(p.relative_to(r.root)) for pattern in FOLDERS[kind] for p in r.root.glob(pattern)})
    return {"child": sum(p["pid"] == child for p in rows), "grand": sum(p["pid"] == grand for p in rows),
            "chrome": len(chrome), "other": sum(p["pid"] not in known for p in rows), "folders": folders,
            "other_cmds": [p["cmd"][:200] for p in rows if p["pid"] not in known],
            "record": (r.root / "h" / "open-slide" / "server-record.json").exists()}


def record(row: dict) -> None:
    out = os.environ.get("QS_MEASURE_OUT")
    if out:
        name = "-".join(str(row[k]) for k in ("route", "end", "mode")).replace("/", "_")
        (Path(out) / f"{name}.json").write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")


def measure(route: str, kind: str, fn: str, args: tuple, end: str, mode: str = "A", settle: float = 2.0,
            chrome: bool = False, at: str = "term-child", **env) -> dict:
    """1 回走らせて数える。end は timeout・error・INT・TERM。INT と TERM は、偽の子が SIGTERM を受けたあと（停止中）に送る。"""
    signalled = end in ("INT", "TERM")
    with box() as r:
        drive(r, fn, *args, "timeout" if signalled else end, mode=mode, **env)
        row = {"route": route, "end": end if at == "term-child" else f"{end}-{at}", "mode": mode}
        try:
            if signalled:
                r.until(f"停止中（{at}）", lambda: (r.root / "f" / at).exists(), 90)
                if at != "term-child":
                    row["term_before_send"] = (r.root / "f" / "term-child").exists()
                alive = any(p["pid"] == pid_of(r, "child") for p in r.alive())
                sent = time.time()
                os.kill(r.proc.pid, getattr(signal, "SIG" + end))          # 起こした Python だけに送る
                row.update(child_alive_at_send=alive,
                           term_to_send=round(sent - float((r.root / "f" / at).read_text(encoding="utf-8")), 3))
            row["rc"] = r.proc.wait(timeout=90)
            if signalled and (r.root / "f" / "term-child").exists():
                row["send_to_term"] = round(float((r.root / "f" / "term-child").read_text(encoding="utf-8")) - sent, 3)
            time.sleep(settle)
            row.update(count(r, kind), ready=(r.root / "f" / "ready").exists(), chrome_seen=r.chrome_seen,
                       term_child=(r.root / "f" / "term-child").exists(), term_grand=(r.root / "f" / "term-grand").exists(),
                       said=r.said()[-400:])
        except (AssertionError, subprocess.TimeoutExpired) as e:
            row.update(unmeasured=str(e)[-600:])
        record(row)
    check("unmeasured" not in row, f"未測定 {route} {end} {mode}: {row.get('unmeasured')}")
    check(row["ready"], f"子が起きていない {route} {end} {mode}\n{row['said']}")
    if signalled:
        check(row["child_alive_at_send"], f"合図を送ったとき、子が居ない {route} {end}")
    if chrome:
        check(row["chrome_seen"], f"Chrome が起きていない {route} {end}\n{row['said']}")
    return row


def clean(rows: list[dict]) -> None:
    bad = [f"{r['route']} {r['end']} {r['mode']}: 子 {r['child']}・孫 {r['grand']}・ほか {r['other']}・Chrome {r['chrome']}・"
           f"フォルダ {r['folders']}・起動の記録 {r['record']}" for r in rows
           if r["child"] or r["grand"] or r["other"] or r["chrome"] or r["folders"] or r["record"]]
    check(not bad, "残った:\n" + "\n".join(bad))


def need_posix() -> None:
    if os.name == "nt":
        isolated.skip("Windows は未確認")


def need_chrome() -> None:
    need_posix()
    if B.chrome(B.core_cfg())[0] is None:
        isolated.skip("Chrome が無い")
    missing = B.missing(B.core_cfg())
    check(not missing, "Chrome はあるのに道具が足りない: " + "・".join(missing))


# --- 駆動側（別のプロセスで呼ばれる） --------------------------------------------------------------

def ready_file() -> Path:
    return Path(os.environ["QS_FAKE_DIR"]) / "ready"


def inject(method: str) -> None:
    """子の最初の wait・communicate を、子が起きたあとの例外にする（停止の関数は差し替えない）。"""
    from slidecore import oscompat as OS
    real = OS.popen_group

    def popen(*a, **kw):
        proc = real(*a, **kw)
        original = getattr(proc, method)

        def boom(*a, **kw):
            setattr(proc, method, original)
            wait_for(ready_file())
            raise RuntimeError("試験の例外")

        setattr(proc, method, boom)
        return proc

    OS.popen_group = popen


def draw(route: str, where: str, end: str) -> None:
    """painter.command か codex_run.generate を、直接（main）か Runner のワーカーで呼ぶ。合図の差し込みは cli.run と同じ。"""
    from slidecore import codex_run as X
    from slidecore import oscompat as OS
    from slidecore import painter as PT
    root = Path(os.environ["QS_FAKE_DIR"]).parent
    exe = str(fake(root / "bin"))

    def should_stop() -> bool:
        if end == "error" and ready_file().exists():
            raise RuntimeError("試験の例外")
        return False

    def work(*_):
        to = root / "out" / "slide-01.png"
        to.parent.mkdir(exist_ok=True)
        if route == "painter":
            return PT.command(exe, "x", [], to, shape="landscape", timeout=3, should_stop=should_stop)
        return X.generate(exe, b"{}", "x", [], to, root / "out" / "logs", timeout=3, should_stop=should_stop)

    OS.exit_on_stop(always=("SIGTERM",))
    if where == "main":
        work()
    else:
        for _, _, err in X.Runner(1, 1, log=print).run([{"no": 1}], work):
            print(err)


def auth(end: str) -> None:
    """codex_run._run_auth_cmd。扱いは差さない（image_slide.py の auth・deck の口と同じ）。"""
    from slidecore import codex_run as X
    exe = str(fake(Path(os.environ["QS_FAKE_DIR"]).parent / "bin"))
    if os.environ.get("QS_MARK_WAIT"):          # 子の準備ができてから、親が待ちに入る所で印を書く
        real = subprocess.Popen.communicate

        def waiting(self, *a, **k):
            wait_for(ready_file())
            folder = Path(os.environ["QS_FAKE_DIR"])
            (folder / "waiting.tmp").write_text(str(time.time()), encoding="utf-8")
            os.replace(folder / "waiting.tmp", folder / "waiting")
            return real(self, *a, **k)

        subprocess.Popen.communicate = waiting
    X._run_auth_cmd([exe, "login", "status"], int(os.environ.get("QS_AUTH_TIMEOUT", "3")), "ログインの確認")


def cli_entry(*argv: str) -> None:
    import runpy
    sys.argv = ["slide.py", *argv]
    runpy.run_path(str(REPO / "skills" / "quick-slide" / "scripts" / "slide.py"), run_name="__main__")


def step(end: str) -> None:
    """`slide.py open-slide` の導入の 1 段目。npm・npx は偽物。"""
    from slidecore import clidirs as CLI
    from slidecore import open_slide_workspace as WS
    bin_dir = Path(os.environ["QS_FAKE_DIR"]).parent / "bin"
    fake(bin_dir, "npm")
    fake(bin_dir, "npx")
    os.environ["PATH"] = f"{bin_dir}{os.pathsep}{os.environ['PATH']}"
    for name in ("npm", "npx"):
        check(str(CLI.which(name)).startswith(str(bin_dir)), f"偽の {name} が選ばれない")
    WS.INIT_TIMEOUT = 3
    if end == "error":
        inject("wait")
    cli_entry("open-slide", "--no-open")


def server(end: str) -> None:
    """`slide.py open-slide` のサーバの起動。作業場所は偽物で、サーバは準備ができない。"""
    from slidecore import open_slide_workspace as WS
    from slidecore import places as PL
    ws = PL.open_slide_workspace()
    core = ws / "node_modules" / "@open-slide" / "core"
    fake(core, "bin.js")
    for path in (ws / "package.json", ws / "open-slide.config.ts", core / "package.json"):
        path.write_text("{}", encoding="utf-8")
    WS.check_node = lambda: sys.executable
    WS.START_TIMEOUT, WS.STOP_TIMEOUT = 3, 5
    if end == "unrecorded":                     # 孫を記録する前の例外
        note, calls = WS._note_children, []

        def noting(base, record):
            calls.append(1)
            if len(calls) == 1:
                wait_for(ready_file())
                raise RuntimeError("試験の例外")
            note(base, record)

        WS._note_children = noting
    if end == "notefails":                      # 記録の補いが、いつも OSError でない例外になる
        def failing(base, record):
            wait_for(ready_file())
            raise ValueError("試験の例外")

        WS._note_children = failing
    if end == "error":                          # 孫を記録した後の例外
        real = WS._read_server

        def read(ws):
            if ready_file().exists() and (WS._read_record(None) or {}).get("children"):
                raise RuntimeError("試験の例外")
            return real(ws)

        WS._read_server = read
    cli_entry("open-slide", "--no-open", "--port", str(WS._free_port()))


def checking(end: str) -> None:
    """`slide.py open-slide-check`。node は偽物（HTML_SLIDE_NODE）。"""
    from slidecore import open_slide_check as C
    root = Path(os.environ["QS_FAKE_DIR"]).parent
    os.environ["HTML_SLIDE_NODE"] = str(fake(root / "bin"))
    C.PAGE_TIMEOUT, C.SPARE_TIMEOUT, C.STOP_TIMEOUT = 2, 1, int(os.environ.get("QS_CHECK_WAIT", "2"))
    if end == "error":
        C.PAGE_TIMEOUT = 30
        os.environ["QS_FAKE_BROKEN"] = "1"
    cli_entry("open-slide-check", "demo", "--url", "http://127.0.0.1", "--out", str(root / "out"))


def dist(end: str) -> None:
    """tools/open_slide_dist.py の verify。ビルドの子は偽物で、一時フォルダと run() は本物。"""
    sys.path.insert(0, str(REPO / "tools"))
    import open_slide_dist as D
    exe = str(fake(Path(os.environ["QS_FAKE_DIR"]).parent / "bin"))
    D.build = lambda work, package=None: (D.run([sys.executable, exe], work, 3), work / "dist")[1]
    if end == "error":
        inject("communicate")
    sys.exit(D.main(["verify"]))


def export(url: str, end: str) -> None:
    """本物の export-open-slide と本物の Chrome。開発サーバは偽の子（孫つき）で、画面は url の偽物。"""
    from slidecore import open_slide_export as X
    root = Path(os.environ["QS_FAKE_DIR"]).parent
    out = root / "out"
    out.mkdir()
    core = out / "core.json"
    core.write_text(json.dumps({"version": X.VERIFIED}), encoding="utf-8")
    exe = str(fake(root / "bin"))
    X.WS.check = lambda ws, deck: (out, core, B.node(B.core_cfg())[0])
    X.copy_workspace = lambda run, *a: run.scratch

    def start_server(run, copy, node, env):
        run.spawn("server", [sys.executable, exe], run.scratch, env)
        wait_for(ready_file())
        return url + "/"

    X.start_server = start_server
    if end == "timeout":
        real = X.start_chrome

        def start_chrome(run, chrome):
            endpoint = real(run, chrome)
            run.deadline = time.monotonic() + 3
            return endpoint

        X.start_chrome = start_chrome
    sys.exit(X.main(["--workspace", str(out), "--deck", "demo", "--out", str(out), "--format", "pdf"]))


def export_windows_normal() -> None:
    """Windows を模擬する: Job が無く、子は正常に終わっている。最初の finish と後片付けの stop。taskkill は記録だけ。"""
    from slidecore import open_slide_export as X
    from slidecore import oscompat as OS
    root = Path(os.environ["QS_FAKE_DIR"]).parent
    (root / "scratch").mkdir()
    run = X.Run(60, root / "scratch")
    proc = run.spawn("config", [sys.executable, "-c", "pass"], root, dict(os.environ))
    proc.wait(timeout=30)
    real_run, sent = subprocess.run, []

    def fake_run(cmd, **kw):
        if cmd[0] == "taskkill":
            sent.append(cmd)
            return subprocess.CompletedProcess(cmd, 0)
        return real_run(cmd, **kw)

    OS.WINDOWS, OS.group_kwargs, subprocess.run = True, dict, fake_run
    try:
        run.finish("config", proc)
        first = "stopped"
    except X.Stop:
        first = "failed"
    stopped = run.stop()
    print(json.dumps({"first": first, "taskkill": len(sent), "left": len(run.procs), "stop": stopped}))


def export_windows() -> None:
    """Windows を模擬する: Job が無く、最初の停止が失敗し、子が終わったあとに後片付けがもう一度止める。taskkill は記録だけ。"""
    from slidecore import open_slide_export as X
    from slidecore import oscompat as OS
    root = Path(os.environ["QS_FAKE_DIR"]).parent
    exe = str(fake(root / "bin"))
    (root / "scratch").mkdir()
    run = X.Run(60, root / "scratch")
    proc = run.spawn("server", [sys.executable, exe], root, dict(os.environ))
    wait_for(ready_file())
    real_run, real_kill, sent = subprocess.run, proc.kill, []

    def fake_run(cmd, **kw):
        if cmd[0] == "taskkill":
            sent.append((cmd[-1], proc.poll() is not None))
            return subprocess.CompletedProcess(cmd, 0)
        return real_run(cmd, **kw)

    X.STOP_GRACE = 0.5
    OS.WINDOWS, OS.group_kwargs, subprocess.run = True, dict, fake_run
    proc.kill = lambda: None                      # taskkill が効かず、kill も通らない
    try:
        run.finish("server", proc)
        first = "stopped"
    except X.Stop:
        first = "failed"
    before = len(sent)
    real_kill()                                   # そのあとで、子は終わる
    proc.wait(timeout=10)
    run.stop()
    print(json.dumps({"first": first, "first_taskkill": before, "second_taskkill": len(sent) - before,
                      "to_finished_pid": sum(done for _, done in sent)}))


def probe(route: str, html: str, end: str) -> None:
    """`*_probe.mjs` を呼ぶ試験の道（common.run_probe）。Chrome は puppeteer_hold で、最初の newPage の前に止まっている。"""
    if route == "player":
        import test_build as T
        call = lambda t: T.player_probe(Path(html), timeout=t)                           # noqa: E731
    elif route == "live":
        import test_live as T
        call = lambda t: T.probe(Path(html), Path(os.environ["TMPDIR"]) / "s.png", timeout=t)   # noqa: E731
    else:
        import test_motion as T
        call = lambda t: T.probe("motion_probe.mjs", html, timeout=t)                     # noqa: E731
    if end == "error":
        real = subprocess.Popen.communicate

        def boom(self, *a, **kw):
            subprocess.Popen.communicate = real
            wait_for(Path(os.environ["QS_FAKE_DIR"]) / "go")          # 親が Chrome の起動を確かめた印
            raise RuntimeError("試験の例外")

        subprocess.Popen.communicate = boom
    try:
        call(PROBE_TIMEOUT if end == "timeout" else 120)
    except subprocess.TimeoutExpired:
        print("TIMEOUT_EXPIRED")


# --- 経路ごとの試験 --------------------------------------------------------------------------

def drawing(route: str, where: str, end: str) -> None:
    need_posix()
    name, kind = f"{route}/{where}", "painter" if route == "painter" else "codex"
    cases = [("INT", "A"), ("TERM", "A")] if end == "signal" else [(end, "A"), (end, "B")]
    clean([measure(name, kind, "draw", (route, where), e, m) for e, m in cases])


def t_painter_main_timeout():
    """描くコマンド（直接呼び）: 時間切れで子も孫も残らない"""
    drawing("painter", "main", "timeout")


def t_painter_main_error():
    """描くコマンド（直接呼び）: 例外で子も孫も残らない"""
    drawing("painter", "main", "error")


def t_painter_main_signal():
    """描くコマンド（直接呼び）: 停止中の SIGINT・SIGTERM で子も孫も残らない"""
    drawing("painter", "main", "signal")


def t_painter_worker_timeout():
    """描くコマンド（ワーカー）: 時間切れで子も孫も残らない"""
    drawing("painter", "worker", "timeout")


def t_painter_worker_error():
    """描くコマンド（ワーカー）: 例外で子も孫も残らない"""
    drawing("painter", "worker", "error")


def t_painter_worker_signal():
    """描くコマンド（ワーカー）: 停止中の SIGINT・SIGTERM で子も孫も残らない"""
    drawing("painter", "worker", "signal")


def t_codex_main_timeout():
    """Codex の描画（直接呼び）: 時間切れで子・孫・隔離ホームが残らない"""
    drawing("codex", "main", "timeout")


def t_codex_main_error():
    """Codex の描画（直接呼び）: 例外で子・孫・隔離ホームが残らない"""
    drawing("codex", "main", "error")


def t_codex_main_signal():
    """Codex の描画（直接呼び）: 停止中の SIGINT・SIGTERM で子・孫・隔離ホームが残らない"""
    drawing("codex", "main", "signal")


def t_codex_worker_timeout():
    """Codex の描画（ワーカー）: 時間切れで子・孫・隔離ホームが残らない"""
    drawing("codex", "worker", "timeout")


def t_codex_worker_error():
    """Codex の描画（ワーカー）: 例外で子・孫・隔離ホームが残らない"""
    drawing("codex", "worker", "error")


def t_codex_worker_signal():
    """Codex の描画（ワーカー）: 停止中の SIGINT・SIGTERM で子・孫・隔離ホームが残らない"""
    drawing("codex", "worker", "signal")


def t_auth_timeout():
    """Codex の認証の確認: 時間切れで子・孫が残らない"""
    need_posix()
    clean([measure("auth", "auth", "auth", (), "timeout", m) for m in ("A", "B")])


def t_auth_signal():
    """Codex の認証の確認: 停止中の SIGINT・SIGTERM で子・孫が残らない"""
    need_posix()
    clean([measure("auth", "auth", "auth", (), e, "A") for e in ("INT", "TERM")])


def t_auth_term_while_waiting():
    """Codex の認証の確認: 終了を待っている間の SIGTERM でも、子・孫が残らない（端末を閉じた・外から止めた）"""
    need_posix()
    row = measure("auth", "auth", "auth", (), "TERM", "A", at="waiting", QS_AUTH_TIMEOUT="30", QS_MARK_WAIT="1")
    check(not row["term_before_send"], "終了を待っている間ではない")
    clean([row])


def entry(route: str, kind: str, fn: str, end: str) -> None:
    """slide.py の口と dist。ここで送る合図は SIGINT。SIGTERM は `term` の 4 本で見る。"""
    need_posix()
    cases = [("INT", "A")] if end == "signal" else [(end, "A"), (end, "B")]
    clean([measure(route, kind, fn, (), e, m) for e, m in cases])


def term(route: str, kind: str, fn: str) -> None:
    """cli.run を通らない口の SIGTERM（停止中）。子・孫・一時フォルダ・起動の記録が残らない。"""
    need_posix()
    clean([measure(route, kind, fn, (), "TERM", "A")])


def t_step_timeout():
    """導入の 1 段: 時間切れで子・孫・作りかけのフォルダが残らない"""
    entry("step", "step", "step", "timeout")


def t_step_error():
    """導入の 1 段: 例外で子・孫・作りかけのフォルダが残らない"""
    entry("step", "step", "step", "error")


def t_step_signal():
    """導入の 1 段: 停止中の SIGINT で子・孫・作りかけのフォルダが残らない"""
    entry("step", "step", "step", "signal")


def t_step_signal_term():
    """導入の 1 段: 停止中の SIGTERM で子・孫・一時フォルダが残らない"""
    term("step", "step", "step")


def t_server_timeout():
    """サーバの起動: 準備の時間切れで子・孫が残らない"""
    entry("server", "server", "server", "timeout")


def t_server_error():
    """サーバの起動: 準備の例外で子・孫が残らない"""
    entry("server", "server", "server", "error")


def t_server_error_before_noted():
    """サーバの起動: 孫を記録に載せる前の例外でも、子・孫・起動の記録が残らない"""
    need_posix()
    clean([measure("server", "server", "server", (), "unrecorded", m) for m in ("A", "B")])


def t_server_note_fails():
    """サーバの起動: 記録の補いが失敗しても停止へ進み、子・孫が残らない（型 B の孫は、記録に無ければ止めないので A だけ）"""
    need_posix()
    clean([measure("server", "server", "server", (), "notefails", "A")])


def t_server_abandon_after_reap():
    """サーバの起動: 子を回収した後は、組の番号で子を記録に足さない（番号が使い回されうる）"""
    need_posix()
    from slidecore import open_slide_workspace as WS
    proc = subprocess.Popen([sys.executable, "-c", "pass"], start_new_session=True)
    proc.wait(timeout=30)
    noted: list = []
    WS._note_children = lambda *a: noted.append(a)
    WS._terminate = lambda *a: True
    check(WS._abandon(tmp(), tmp(), proc, {"pid": proc.pid, "pgid": proc.pid, "start": None}), "止められた扱いにならない")
    check(not noted, "回収した後に、組の子を記録に足した")


def t_server_signal():
    """サーバの起動: 失敗の停止中の SIGINT で子・孫が残らない"""
    entry("server", "server", "server", "signal")


def t_server_signal_term():
    """サーバの起動: 停止中の SIGTERM で子・孫・一時フォルダが残らない"""
    term("server", "server", "server")


def t_check_timeout():
    """図解の検査: 応答の時間切れで子・孫・プロファイルが残らない"""
    entry("check", "check", "checking", "timeout")


def t_check_error():
    """図解の検査: 壊れた知らせの例外で子・孫・プロファイルが残らない"""
    entry("check", "check", "checking", "error")


def t_check_signal():
    """図解の検査: 停止中の SIGINT で子・孫・プロファイルが残らない"""
    entry("check", "check", "checking", "signal")


def t_check_signal_term():
    """図解の検査: 停止中の SIGTERM で子・孫・一時フォルダが残らない"""
    term("check", "check", "checking")


def t_dist_timeout():
    """dist の作り直し: 時間切れで子・孫・一時フォルダが残らない"""
    entry("dist", "dist", "dist", "timeout")


def t_dist_error():
    """dist の作り直し: 例外で子・孫・一時フォルダが残らない"""
    entry("dist", "dist", "dist", "error")


def t_dist_signal():
    """dist の作り直し: 停止中の SIGINT で子・孫・一時フォルダが残らない"""
    entry("dist", "dist", "dist", "signal")


def t_dist_signal_term():
    """dist の作り直し: 停止中の SIGTERM で子・孫・一時フォルダが残らない"""
    term("dist", "dist", "dist")


def t_check_signal_while_waiting():
    """図解の検査: node の終了を待っている間の SIGINT でも、子・孫・プロファイルが残らない"""
    need_posix()
    row = measure("check", "check", "checking", (), "INT", "A", at="eof", QS_CHECK_WAIT="10")
    check(not row["term_before_send"], "終了を待っている間ではない")
    clean([row])
    check(row.get("send_to_term", 99) < 3, f"終了を待ち切ってから停止した: 合図から {row.get('send_to_term')} 秒")


def shell_term(fn: str) -> None:
    """cli.run を通らない口に停止中の SIGTERM を送ると、シェルから見た終了値は 143。"""
    need_posix()
    with box() as r:
        drive(r, fn, "timeout", shell=True)
        r.until("停止中（子が SIGTERM を受けた）", lambda: (r.root / "f" / "term-child").exists(), 90)
        os.kill(int((r.root / "f" / "py.pid").read_text(encoding="utf-8")), signal.SIGTERM)
        r.proc.wait(timeout=90)
        said = r.said()
    check("shell=143" in said, said)


def t_step_shell_status():
    """導入の 1 段: SIGTERM の終了値は、シェルから見て 143"""
    shell_term("step")


def t_server_shell_status():
    """サーバの起動: SIGTERM の終了値は、シェルから見て 143"""
    shell_term("server")


def t_check_shell_status():
    """図解の検査: SIGTERM の終了値は、シェルから見て 143"""
    shell_term("checking")


def t_dist_shell_status():
    """dist の作り直し: SIGTERM の終了値は、シェルから見て 143"""
    shell_term("dist")


def exporting(end: str) -> None:
    need_chrome()
    import test_browser_lifecycle as L
    cases = [("INT", "A"), ("TERM", "A")] if end == "signal" else [(end, "A"), (end, "B")]
    page = L.Fake(L.EXPORT_PAGE)
    try:
        with L.dead_url() as dead:
            url = dead if end == "error" else page.url
            env = {"NODE_OPTIONS": f'--require="{HOLD_JS}"', "QS_TEST_HOLD": str(Path(tmp()) / "hold")} if end != "error" else {}
            clean([measure("export", "export", "export", (url,), e, m, chrome=True, **env) for e, m in cases])
    finally:
        page.close()


def t_export_fake_server_timeout():
    """書き出し: 締め切りで Chrome・サーバの子と孫・作業フォルダが残らない"""
    exporting("timeout")


def t_export_fake_server_error():
    """書き出し: 失敗で Chrome・サーバの子と孫・作業フォルダが残らない"""
    exporting("error")


def t_export_fake_server_signal():
    """書き出し: 停止中の SIGINT・SIGTERM で Chrome・サーバの子と孫・作業フォルダが残らない"""
    exporting("signal")


def t_export_no_second_taskkill():
    """Windows（模擬）の書き出し: 停止に失敗したあと、終わった PID に taskkill を送らない"""
    need_posix()
    with box() as r:
        drive(r, "export_windows")
        rc = r.proc.wait(timeout=60)
        said = r.said()
    check(rc == 0, said)
    got = json.loads(said.strip().splitlines()[-1])
    record({"route": "export-windows-sim", "end": "stop-fail", "mode": "A", "rc": rc, **got})
    check(got["first"] == "failed", said)
    check(got["to_finished_pid"] == 0, f"終わった PID に taskkill を送った: {got}")


def t_export_no_taskkill_after_normal_end():
    """Windows（模擬）の書き出し: 正常に終わった子の finish は、taskkill を送らずに成功する"""
    need_posix()
    with box() as r:
        drive(r, "export_windows_normal")
        rc = r.proc.wait(timeout=60)
        said = r.said()
    check(rc == 0, said)
    got = json.loads(said.strip().splitlines()[-1])
    record({"route": "export-windows-normal", "end": "normal", "mode": "A", "rc": rc, **got})
    check(got == {"first": "stopped", "taskkill": 0, "left": 0, "stop": True}, str(got))


# --- 停止の失敗の出し方と、Job の無い Windows（模擬） ------------------------------------------------

# 正常に終わる子。route ごとに、成功と読まれる物だけを残す
DONE = {
    "painter": "import json, sys\nfrom PIL import Image\nImage.new('RGB', (8, 8)).save(json.load(sys.stdin)['out'])\n",
    "codex": "import os\nfrom PIL import Image\nImage.new('RGB', (8, 8)).save(os.path.join(os.environ['CODEX_HOME'], 'generated_images', 'a.png'))\n",
    "check": "import json, sys\nsys.stdin.readline()\nfor e in ({'total': 1}, {'page': 1, 'found': []}, {'done': True}):\n    print('@@ ' + json.dumps(e), flush=True)\n",
}
SLEEP = "import time\ntime.sleep(40)\n"
DONE["auth"] = "print('Logged in using ChatGPT')\n"


def outcome(route: str, how: str) -> None:
    """how: failed（正常終了だが止められない）・failed_timeout（時間切れのうえ止められない）・jobless（Job が無く正常終了）。"""
    from slidecore import codex_run as X
    from slidecore import oscompat as OS
    root = Path(os.environ["QS_FAKE_DIR"]).parent
    late = how == "failed_timeout"
    script = root / "child.py"
    script.write_text(f"#!{sys.executable}\n" + (SLEEP if late else DONE.get(route, "")), encoding="utf-8")
    script.chmod(0o755)
    sent: list = []
    if how == "jobless":
        real_popen, real_run = OS.popen_group, subprocess.run

        def fake_run(cmd, **kw):
            if cmd[0] == "taskkill":
                sent.append(cmd)
                return subprocess.CompletedProcess(cmd, 0)
            return real_run(cmd, **kw)

        def popen(*a, **kw):
            proc = real_popen(*a, **kw)          # 起こすのは今の OS のまま。止める所から Windows にする
            OS.WINDOWS, OS.group_kwargs, subprocess.run = True, dict, fake_run
            return proc

        OS.popen_group = popen
    else:
        OS.stop_group = lambda proc, **kw: False
    timeout = 1 if late else 30
    out = root / "out"
    out.mkdir()

    def raises(kind: type, fn) -> BaseException | None:
        try:
            fn()
        except kind as e:
            return e
        return None

    if route in ("painter", "codex"):
        def draw():
            if route == "painter":
                from slidecore import painter as PT
                return PT.command(str(script), "x", [], out / "a.png", shape="landscape", timeout=timeout)
            return X.generate(str(script), b"{}", "x", [], out / "a.png", out / "logs", timeout=timeout)

        e = raises(X.CodexError, draw)
        want = None if how == "jobless" else "timeout" if late else "gen"
        check((e and e.kind) == want, f"{route} {how}: {e}")
        if want == "gen":
            check("止められなかった" in e.detail, str(e))
    elif route == "auth":
        from slidecore import codex_run as X
        got: list = []
        e = raises(X.CodexError, lambda: got.append(X._run_auth_cmd([str(script)], timeout, "確認")))
        if how == "jobless":
            check(e is None and got[0].returncode == 0 and "Logged in using ChatGPT" in got[0].stdout, f"{e} {got}")
        else:
            check(e is not None and e.kind == "auth" and ("秒で終わらなかった" if late else "止められなかった") in e.detail, str(e))
    elif route == "step":
        from slidecore import open_slide_workspace as WS
        e = raises(WS.Problem, lambda: WS._run_step([sys.executable, str(script)], root, root / "step.log", timeout))
        check((e is None) == (how == "jobless"), f"{route} {how}: {e}")
        if e:
            check(e.rc == 1 and ("導入に失敗しました" if late else "止められなかった") in str(e), str(e))
    elif route == "dist":
        sys.path.insert(0, str(REPO / "tools"))
        import open_slide_dist as D
        e = raises(SystemExit, lambda: D.run([sys.executable, str(script)], root, timeout))
        check((e is None) == (how == "jobless"), f"{route} {how}: {e}")
        if e:
            check(("時間切れ" if late else "止められなかった") in str(e), str(e))
    elif route == "check":
        from slidecore import open_slide_check as C
        os.environ["HTML_SLIDE_NODE"] = str(script)
        C.PAGE_TIMEOUT, C.SPARE_TIMEOUT, C.STOP_TIMEOUT = (1, 0, 1) if late else (30, 0, 5)
        rc = C.main(["demo", "--url", "http://127.0.0.1", "--out", str(out)])
        print(f"rc={rc}")
    else:
        from slidecore import open_slide_export as E
        run = E.Run(60, out)
        proc = run.spawn("config", [sys.executable, "-c", "pass"], root, dict(os.environ))
        proc.wait(timeout=30)
        e = raises(E.Stop, lambda: run.finish("config", proc))
        check(e is not None and e.rc == 1 and "子プロセスを止められなかった" in str(e), str(e))
        check(run.stop() is False, "Run.stop が失敗を返さない")
    print(f"taskkill={len(sent)} OUTCOME_OK")


def outcomes(route: str, hows: tuple) -> None:
    need_posix()
    for how in hows:
        with box() as r:
            drive(r, "outcome", route, how)
            rc = r.proc.wait(timeout=90)
            said = r.said()
        check(rc == 0 and "taskkill=0 OUTCOME_OK" in said, f"{route} {how} rc={rc}\n{said}")
        if route == "check":
            left = how != "jobless"
            check("rc=0" in said and ("片付けが終わっていません" in said) == left, f"{route} {how}\n{said}")
            if how == "failed_timeout":
                check("測れなかった: 時間内に応答がありません" in said, said)
        elif how == "failed_timeout":
            check("NG: 起こした子の組を止められなかった" in said, f"{route} {how}: stderr に出ていない\n{said}")


ALL_HOWS = ("failed", "failed_timeout", "jobless")


def t_outcome_painter():
    """描くコマンド: 停止の失敗は CodexError、時間切れはそのまま。Job の無い正常終了は成功"""
    outcomes("painter", ALL_HOWS)


def t_outcome_codex():
    """Codex の描画: 停止の失敗は CodexError、時間切れはそのまま。Job の無い正常終了は成功"""
    outcomes("codex", ALL_HOWS)


def t_outcome_auth():
    """Codex の認証の確認: 戻り値はそのまま。停止の失敗は CodexError（auth）"""
    outcomes("auth", ALL_HOWS)


def t_outcome_step():
    """導入の 1 段: 停止の失敗は Problem、時間切れはそのまま。Job の無い正常終了は成功"""
    outcomes("step", ALL_HOWS)


def t_outcome_dist():
    """dist の作り直し: 停止の失敗は SystemExit、時間切れはそのまま。Job の無い正常終了は成功"""
    outcomes("dist", ALL_HOWS)


def t_outcome_check():
    """図解の検査: 停止の失敗は「片付けが終わっていません」で、終了コードは 0 のまま"""
    outcomes("check", ALL_HOWS)


def t_outcome_export():
    """書き出し: 停止の失敗は Stop（終了コード 1）で、Run.stop は False"""
    outcomes("export", ("failed",))


def built(deck: str) -> str:
    """probe に開かせる deck.html。組み立ては見張りの外で済ませる。"""
    out = tmp() / "deck"
    subprocess.run([sys.executable, str(REPO / "skills" / "quick-slide" / "scripts" / "slide.py"), "build",
                    str(REPO / "samples" / "decks" / deck), "--out", str(out), "--format", "png"],
                   check=True, stdout=subprocess.DEVNULL, timeout=300, env=B.child_env(B.core_cfg()))
    return str(out / "deck.html")


def probing(route: str, end: str) -> None:
    need_chrome()
    html = built("steps")
    with box() as r:
        drive(r, "probe", route, html, end, NODE_OPTIONS=f'--require="{HOLD_JS}"', QS_TEST_HOLD=str(r.root / "hold"))
        r.until("Chrome が起きてページを開く前", lambda: (r.root / "hold").exists() and r.chrome_up(), 60)
        up = count(r, "probe")["chrome"]
        (r.root / "f" / "go").write_text("", encoding="utf-8")
        if end == "INT":
            os.kill(r.proc.pid, signal.SIGINT)
        rc = r.proc.wait(timeout=90)
        time.sleep(5)
        row = {"route": f"probe/{route}", "end": end, "mode": "real", "rc": rc, "chrome_up": up, **count(r, "probe"),
               "said": r.said()[-400:]}
        record(row)
    check(up > 0, f"Chrome が起きていない\n{row['said']}")
    if end == "timeout":
        check("TIMEOUT_EXPIRED" in row["said"], f"時間切れになっていない\n{row['said']}")
    clean([row])


def t_probe_player_timeout():
    """player の probe: 時間切れで Chrome もプロファイルも残らない"""
    probing("player", "timeout")


def t_probe_live_timeout():
    """live の probe: 時間切れで Chrome もプロファイルも残らない"""
    probing("live", "timeout")


def t_probe_motion_timeout():
    """motion の probe: 時間切れで Chrome もプロファイルも残らない"""
    probing("motion", "timeout")


def t_probe_motion_error():
    """motion の probe: 例外で Chrome もプロファイルも残らない"""
    probing("motion", "error")


def t_probe_motion_int():
    """motion の probe: 中断（SIGINT）で Chrome もプロファイルも残らない"""
    probing("motion", "INT")


# --- 番号の使い回しと、壊れた標準エラー -----------------------------------------------------------

BYSTANDER = """import os, signal, sys, time
def term(*_):
    open(sys.argv[2], 'w').close()
signal.signal(signal.SIGTERM, term)
signal.alarm(60)
open(sys.argv[1], 'w').close()
while True:
    time.sleep(0.05)
"""


class Reaped:
    """回収した親のふり。pid は、別の組の番号。`first` 回目までの poll は、まだ回収していないと答える。"""

    def __init__(self, pid: int, first: int = 0):
        self.pid, self.returncode, self.left = pid, None if first else 0, first

    def poll(self):
        if self.left:
            self.left -= 1
        else:
            self.returncode = 0
        return self.returncode


@contextlib.contextmanager
def bystander():
    """自分で起こした別の組。SIGTERM を受けると印を書いて、生き続ける。"""
    from slidecore import oscompat as OS
    folder = tmp()
    ready, term = folder / "ready", folder / "term"
    other = OS.popen_group([sys.executable, "-c", BYSTANDER, str(ready), str(term)])
    try:
        wait_for(ready)
        yield other, term
    finally:
        other.kill()
        other.wait()


def survives(other: subprocess.Popen) -> bool:
    try:
        other.wait(timeout=0.5)
    except subprocess.TimeoutExpired:
        return True
    return False


def t_reused_group_number():
    """停止: 回収した後に、同じ番号の別の組があっても、合図を送らずに True"""
    need_posix()
    from slidecore import oscompat as OS
    with bystander() as (other, term):
        ok = OS.stop_group(Reaped(other.pid), grace=0.5)
        check(survives(other) and not term.exists(), f"別の組に合図が届いた（SIGTERM {term.exists()}・終了値 {other.poll()}）")
        check(ok, "止められなかったことになった")


def t_reused_group_number_later():
    """停止: SIGTERM の後で回収して番号が使い回されたら、SIGKILL を送らない（送る直前に毎回確かめる）"""
    need_posix()
    from slidecore import oscompat as OS
    with bystander() as (other, term):
        ok = OS.stop_group(Reaped(other.pid, first=1), grace=0.5)
        check(survives(other), f"別の組が SIGKILL された（終了値 {other.poll()}）")
        check(ok and term.exists(), f"{ok} {term.exists()}")


class BrokenPipe:
    def write(self, text):
        raise BrokenPipeError("試験の壊れた口")

    def flush(self):
        raise BrokenPipeError("試験の壊れた口")


def closed_stream():
    stream = io.StringIO()
    stream.close()                                # 書くと ValueError
    return stream


@contextlib.contextmanager
def broken(stream, fails):
    """標準エラーを壊し、`fails(proc)` の子は停止が失敗したことにする（子は本物の停止で止める）。停止した順を返す。"""
    from slidecore import oscompat as OS
    real_stop, real_err, seen = OS.stop_group, sys.stderr, []

    def stop_group(proc, **kw):
        seen.append(proc)
        return real_stop(proc, **kw) and not fails(proc)

    OS.stop_group, sys.stderr = stop_group, stream
    try:
        yield seen
    finally:
        OS.stop_group, sys.stderr = real_stop, real_err


def t_broken_stderr_keeps_exception():
    """停止の失敗を書けなくても、進行中の TimeoutExpired・KeyboardInterrupt が残る"""
    need_posix()
    from slidecore import oscompat as OS
    cmd = [sys.executable, "-c", SLEEP]
    real = subprocess.Popen.communicate

    def interrupted(self, *a, **k):
        raise KeyboardInterrupt

    got = []
    for stream in (BrokenPipe(), closed_stream()):
        for kind in (subprocess.TimeoutExpired, KeyboardInterrupt):
            with broken(stream, lambda proc: True) as seen:
                if kind is KeyboardInterrupt:
                    subprocess.Popen.communicate = interrupted
                try:
                    OS.run_group(cmd, timeout=0.5, grace=1.0)
                    end = None
                except BaseException as e:      # noqa: BLE001 - 何が残ったかを見る
                    end = type(e)
                finally:
                    subprocess.Popen.communicate = real
            for proc in seen:
                proc.wait(timeout=10)
            got.append((type(stream).__name__, kind.__name__, end.__name__ if end else None))
    bad = [g for g in got if g[1] != g[2]]
    check(not bad, f"元の例外が残らない（口・元の例外・出た例外）: {bad}")


def t_broken_stderr_export():
    """書き出し: 停止の失敗を書けなくても、残りの子を止め、`stop` は False・`finish` は Stop のまま"""
    need_posix()
    from slidecore import open_slide_export as X
    for stream in (BrokenPipe(), closed_stream()):
        run = X.Run(60, tmp())
        a, b = (run.spawn(name, [sys.executable, "-c", SLEEP], run.scratch, dict(os.environ)) for name in ("a", "b"))
        try:
            with broken(stream, lambda proc: proc is b) as seen:        # 後に起こした b から止める
                try:
                    end = run.stop()
                except (OSError, ValueError) as e:
                    end = type(e).__name__
            check(end is False and seen == [b, a], f"{type(stream).__name__}: stop の戻り {end}・止めた子 {len(seen)}")
            run.procs = [("a", a)]
            with broken(stream, lambda proc: True):
                try:
                    run.finish("a", a)
                    end = None
                except BaseException as e:      # noqa: BLE001
                    end = type(e).__name__
            check(end == "Stop", f"{type(stream).__name__}: finish から出たのは {end}")
        finally:
            for p in (a, b):
                p.kill()
                p.wait()


# --- quick_slide_setup.py --setup --open-slide の SIGTERM ------------------------------------

SETUP = REPO / "skills" / "quick-slide" / "scripts" / "quick_slide_setup.py"

INIT_DONE = """#!/bin/sh
# init の段を素早く通し、次の npm の段まで進ませる（ネットワークは使わない）
mkdir -p workspace && echo '{}' > workspace/package.json
echo 'const config: OpenSlideConfig = {};' > workspace/open-slide.config.ts
"""


def setup_sigterm(stage: str, mode: str) -> None:
    """偽の npm・npx を PATH の先頭に置き、導入の `stage` の子が起きている間に、親にだけ SIGTERM を送る。"""
    need_posix()
    with box() as r:
        bin_dir = r.root / "bin"
        waiting = fake(r.root / "f")
        hang = f'#!/bin/sh\nexec "{sys.executable}" "{waiting}" "$@"\n'
        for name, text in (("npx", hang if stage == "init" else INIT_DONE), ("npm", hang)):
            bin_dir.mkdir(exist_ok=True)
            (bin_dir / name).write_text(text, encoding="utf-8")
            (bin_dir / name).chmod(0o755)
        env = box_env(r, mode, QUICK_SLIDE_CLI_DIRS="")
        env["PATH"] = os.pathsep.join([str(bin_dir), env.get("PATH", os.environ["PATH"])])
        r.start([sys.executable, str(SETUP), "--setup", "--open-slide"], env)
        r.until("偽の npm が起きる", lambda: (r.root / "f" / "ready").exists(), 60)
        check(any(p["pid"] == pid_of(r, "child") for p in r.alive()), "合図を送る前に、子が居ない")
        check(list((r.root / "h" / "open-slide").glob("creating-*")), "作りかけのフォルダが無い")
        r.proc.send_signal(signal.SIGTERM)
        rc = r.proc.wait(timeout=90)
        time.sleep(1)
        row = count(r, "step")
        check(rc == 128 + signal.SIGTERM, f"終了コード {rc}\n{r.said()[-600:]}")
        check(not (row["child"] or row["grand"] or row["other"] or row["folders"]), f"{stage} {mode} の後に残った: {row}")


def t_setup_open_slide_term_init():
    """open-slide だけの導入: init（npx）の最中の SIGTERM で、子・孫・作りかけのフォルダが残らない"""
    setup_sigterm("init", "A")


def t_setup_open_slide_term_install():
    """open-slide だけの導入: npm の最中の SIGTERM で、子が終わって孫が残る形でも、何も残らない"""
    setup_sigterm("install", "B")


# --- quick_slide_setup.py --setup（--open-slide なし）の SIGTERM と、入れた物の置き方 ------------

def setup_module():
    sys.path.insert(0, str(SETUP.parent))
    import quick_slide_setup as S
    S.open_slide_module()          # 芯を import の道に足す
    return S


def plain_setup_child(stage: str, home: str, fake_script: str) -> None:
    """本物の setup() の手順の繰り返しを流す。入れる手順と入れるコマンドだけを偽物にする（ネットワークも pip も使わない）。"""
    S = setup_module()
    engine = Path(home) / "engines" / "html-slide"
    step = ({"id": "puppeteer-core", "what": "偽の npm", "cmd": [sys.executable, fake_script, str(engine / "node")]}
            if stage == "npm" else {"id": "chrome", "what": "偽の取得", "cmd": None, "path": str(engine / "chrome")})
    S.doctor = lambda _home: (None, {})
    S.print_report = lambda *_: None
    S.plan_steps = lambda *_: ([step], [])
    S.browsers_command = lambda st, *_: [sys.executable, fake_script, st["path"]]
    S.setup(Path(home), yes=True)


def put(base: Path, *names: str) -> None:
    for name in names:
        (base / name).parent.mkdir(parents=True, exist_ok=True)
        (base / name).write_text(name, encoding="utf-8")


def tree(base: Path) -> list[str]:
    """base の下のファイル（base がリンクなら、その先）。"""
    base = base.resolve()
    return sorted(p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file())


def plain_setup_sigterm(stage: str, mode: str, prepare, expect) -> None:
    """入れている最中に親にだけ SIGTERM を送る。

    prepare(engine) は始める前の形を作る。偽の子の作りかけは、入れる先（一時のフォルダか、直接の道なら最終の場所）に置く。
    expect(engine, 入れる先が一時のフォルダだったか, 出力) で、残った物を確かめる。
    """
    need_posix()
    name = "node" if stage == "npm" else "chrome"
    with box() as r:
        engine = r.root / "h" / "engines" / "html-slide"
        engine.parent.mkdir(parents=True)
        prepare(engine)
        drive(r, "plain_setup_child", stage, r.root / "h", fake(r.root / "f"), mode=mode)
        r.until("偽の子が起きる", lambda: (r.root / "f" / "ready").exists(), 60)
        staged = list(engine.resolve().parent.rglob("installing-*/" + name))
        if not staged:                       # 実体の親がリンクの先にある形
            staged = list(r.root.rglob("installing-*/" + name))
        put(staged[0] if staged else engine / name, "half/part")
        check(any(p["pid"] == pid_of(r, "child") for p in r.alive()), "合図を送る前に、子が居ない")
        r.proc.send_signal(signal.SIGTERM)
        rc = r.proc.wait(timeout=90)
        time.sleep(1)
        row = count(r, "auth")
        check(rc == 128 + signal.SIGTERM, f"終了コード {rc}\n{r.said()[-600:]}")
        check(not (row["child"] or row["grand"] or row["other"]), f"{stage} {mode} の後に残った: {row}")
        check(not list(r.root.rglob("installing-*")), "一時のフォルダが残った")
        expect(engine, bool(staged), r.said())


def t_setup_term_first_time():
    """導入（--setup）: 初めての導入を npm・Chrome の最中に止めると、子・孫・最終の場所・一時のフォルダが残らない"""
    for stage, mode in (("npm", "A"), ("chrome", "B")):
        def expect(engine, staged, said):
            check(staged, "一時のフォルダに入れていない")
            check(tree(engine) == [], str(tree(engine)))
            check(not (engine / "node").exists() and not (engine / "chrome").exists(), "最終の場所ができた")

        plain_setup_sigterm(stage, mode, lambda engine: None, expect)


def t_setup_term_chrome_keeps_existing():
    """導入（--setup）: 中身のある Chrome のフォルダで止めても、前からの版は残り、作りかけは入らない"""
    old = "chrome/chrome-headless-shell/old/chrome-headless-shell"

    def expect(engine, staged, said):
        check(staged and tree(engine) == [old], f"{staged} {tree(engine)}")

    plain_setup_sigterm("chrome", "A", lambda engine: put(engine, old), expect)


def t_setup_term_npm_with_content_keeps_it():
    """導入（--setup）: 中身のある puppeteer-core の置き場で止めても、置き場はそのままで、退避先もできない"""
    before = ["node/mine.txt", "node/node_modules/other/index.js", "node/package.json"]

    def expect(engine, staged, said):
        check(staged and tree(engine) == before, f"{staged} {tree(engine)}")
        check([p.name for p in engine.iterdir()] == ["node"], str(list(engine.iterdir())))

    plain_setup_sigterm("npm", "A", lambda engine: put(engine, *before), expect)


def t_setup_term_through_links():
    """導入（--setup）: 最終の場所やその親がリンクでも、止めたときにリンクの先の物は消えない"""
    def base_link(engine):
        put(engine.parent / "elsewhere", "mine/keep")
        engine.mkdir()
        (engine / "chrome").symlink_to(engine.parent / "elsewhere", target_is_directory=True)

    def base_expect(engine, staged, said):
        check((engine / "chrome").is_symlink() and tree(engine.parent / "elsewhere") == ["mine/keep"],
              str(tree(engine.parent / "elsewhere")))

    plain_setup_sigterm("chrome", "A", base_link, base_expect)

    def parent_link(engine):
        put(engine.parent / "elsewhere", "mine/keep")
        engine.symlink_to(engine.parent / "elsewhere", target_is_directory=True)

    def parent_expect(engine, staged, said):
        check(engine.is_symlink() and tree(engine) == ["mine/keep"], str(tree(engine)))

    for stage in ("npm", "chrome"):
        plain_setup_sigterm(stage, "A", parent_link, parent_expect)


def t_setup_term_keeps_files_made_meanwhile():
    """導入（--setup）: 入れている間に最終の場所へ別のファイルができても、止めたときに消さない"""
    need_posix()
    for stage, name in (("npm", "node"), ("chrome", "chrome")):
        with box() as r:
            engine = r.root / "h" / "engines" / "html-slide"
            drive(r, "plain_setup_child", stage, r.root / "h", fake(r.root / "f"))
            r.until("偽の子が起きる", lambda: (r.root / "f" / "ready").exists(), 60)
            put(engine, f"{name}/others")
            r.proc.send_signal(signal.SIGTERM)
            r.proc.wait(timeout=90)
            check(tree(engine) == [f"{name}/others"], str(tree(engine)))


def writes(*names: str, also: Path | None = None, code: int = 0):
    """入れる先に names を作るコマンド。also は、入れている間にほかが作るファイル。"""
    script = ("import pathlib, sys\n"
              "for p in [pathlib.Path(sys.argv[1], n) for n in sys.argv[3:]] + [pathlib.Path(sys.argv[2])] * bool(sys.argv[2]):\n"
              "    p.parent.mkdir(parents=True, exist_ok=True); p.write_text('new')\n"
              f"sys.exit({code})")
    return lambda to: [sys.executable, "-c", script, str(to), str(also or ""), *names]


VERSION = "chrome-headless-shell/v2/bin"


def t_setup_places_what_it_installed():
    """導入の置き方: 無い・空の場所には丸ごと置く。終了コード 0 の子は成功になる（失敗の子は何も置かない）"""
    S = setup_module()
    for step, name in (("puppeteer-core", "node"), ("chrome", "chrome")):
        for empty in (False, True):
            final = tmp() / "engines" / name
            if empty:
                final.mkdir(parents=True)
            check(S.run_install(step, writes(VERSION), final) is True, f"{step} empty={empty}")
            check(tree(final) == [VERSION] and [p.name for p in final.parent.iterdir()] == [name], f"{step} {tree(final.parent)}")
        final = tmp() / "engines" / name
        check(S.run_install(step, writes("half", code=1), final) is False, "失敗が成功になった")
        check(list(final.parent.iterdir()) == [], str(tree(final.parent)))


def t_setup_keeps_others_when_placing():
    """導入の置き方: 入れている間に最終の場所へできた物は残る。Chrome は版だけを足し、同じ名前は上書きしない"""
    S = setup_module()
    final = tmp() / "node"
    check(S.run_install("puppeteer-core", writes("pkg", also=final / "others"), final) is False, "混ぜた")
    check(tree(final) == ["others"] and [p.name for p in final.parent.iterdir()] == ["node"], str(tree(final.parent)))

    final = tmp() / "chrome"
    check(S.run_install("chrome", writes(VERSION, ".metadata", also=final / "others"), final) is True, "版を足せない")
    check(tree(final) == [VERSION, "others"], str(tree(final)))

    final = tmp() / "chrome"
    put(final, "chrome-headless-shell/v1/bin", ".metadata")
    check(S.run_install("chrome", writes(VERSION, ".metadata"), final) is True, "版を足せない")
    check(tree(final) == [".metadata", "chrome-headless-shell/v1/bin", VERSION], str(tree(final)))
    check((final / ".metadata").read_text(encoding="utf-8") == ".metadata", ".metadata を上書きした")

    final = tmp() / "chrome"
    put(final, "chrome-headless-shell/v2/mine")
    check(S.run_install("chrome", writes(VERSION), final) is False, "同じ名前を上書きした")
    check(tree(final) == ["chrome-headless-shell/v2/mine"] and [p.name for p in final.parent.iterdir()] == ["chrome"],
          str(tree(final.parent)))


def t_setup_linked_node_with_content_is_left_alone():
    """導入の置き方: puppeteer-core の置き場がリンクで中身があれば、npm を起こさず何も変えない。先が空なら実体の側に置く"""
    S = setup_module()
    root = tmp()
    put(root / "elsewhere", "mine.txt")
    final = root / "engines" / "node"
    final.parent.mkdir()
    final.symlink_to(root / "elsewhere", target_is_directory=True)
    check(S.run_install("puppeteer-core", writes("ran", also=root / "started"), final) is False, "成功にした")
    check(not (root / "started").exists() and final.is_symlink() and tree(root / "elsewhere") == ["mine.txt"], "変わった")
    check([p.name for p in final.parent.iterdir()] == ["node"], str(list(final.parent.iterdir())))

    (root / "elsewhere" / "mine.txt").unlink()
    check(S.run_install("puppeteer-core", writes("new"), final) is True, "空の先に置けない")
    check(final.is_symlink() and tree(root / "elsewhere") == ["new"], str(tree(root / "elsewhere")))


def swapping(fail: set[int]):
    """中身のある置き場を入れ替える。rename_new の fail 回目を失敗させる。(成否, engines, 出力) を返す。"""
    S = setup_module()
    from slidecore import oscompat as OS
    real, calls = OS.rename_new, []

    def rename(src, dst):
        calls.append(src)
        if len(calls) in fail:
            raise FileExistsError(str(dst))
        real(src, dst)

    final = tmp() / "engines" / "node"
    put(final, "mine.txt")
    said = io.StringIO()
    OS.rename_new = rename
    try:
        with contextlib.redirect_stdout(said):
            ok = S.swap_folder(made_folder(final), final)
    finally:
        OS.rename_new = real
    return ok, final.parent, said.getvalue()


def made_folder(final: Path) -> Path:
    made = final.parent / "installing-x" / "node"
    put(made, "new")
    return made


def t_setup_swap_failure_restores():
    """導入の置き方: 2 回目の付け替えが失敗したら元に戻す。戻せなければ、前の置き場の場所を言って失敗する"""
    ok, engines, said = swapping(set())
    aside = next(engines.glob("node.before-*"))
    check(ok and tree(aside) == ["mine.txt"] and tree(engines / "node") == ["new"] and str(aside) in said, said)

    ok, engines, said = swapping({1})
    check(not ok and tree(engines / "node") == ["mine.txt"] and not list(engines.glob("node.before-*")), said)

    ok, engines, said = swapping({2})
    check(not ok and tree(engines / "node") == ["mine.txt"] and not list(engines.glob("node.before-*")), said)
    check("前の置き場に戻しました" in said, said)

    ok, engines, said = swapping({2, 3})
    aside = next(engines.glob("node.before-*"))
    check(not ok and tree(aside) == ["mine.txt"] and str(aside) in said and "元にも戻せません" in said, said)


def term_during_swap_child(home: str) -> None:
    """1 回目の付け替えの直後に、自分へ SIGTERM を送る。"""
    S = setup_module()
    from slidecore import oscompat as OS
    real = OS.rename_new

    def rename(src, dst):
        real(src, dst)
        if ".before-" in str(dst):
            os.kill(os.getpid(), signal.SIGTERM)

    OS.rename_new = rename
    final = Path(home) / "engines" / "html-slide" / "node"
    script = "import pathlib, sys; p = pathlib.Path(sys.argv[1], 'new'); p.write_text('new')"
    step = {"id": "puppeteer-core", "what": "偽の npm", "cmd": [sys.executable, "-c", script, str(final)]}
    S.doctor = lambda _home: (None, {})
    S.print_report = lambda *_: None
    S.plan_steps = lambda *_: ([step], [])
    S.setup(Path(home), yes=True)


def t_setup_term_during_swap():
    """導入（--setup）: 入れ替えの最中の SIGTERM は、入れ替えを終え、前の置き場の場所を言ってから効く"""
    need_posix()
    with box() as r:
        engine = r.root / "h" / "engines" / "html-slide"
        put(engine, "node/mine.txt")
        drive(r, "term_during_swap_child", r.root / "h")
        rc = r.proc.wait(timeout=90)
        said = r.said()
        check(rc == 128 + signal.SIGTERM, f"終了コード {rc}\n{said[-600:]}")
        aside = next(engine.glob("node.before-*"))
        check(tree(aside) == ["mine.txt"] and tree(engine / "node") == ["new"] and aside.name in said, said[-600:])
        check(not list(engine.glob("installing-*")), "一時のフォルダが残った")


def t_setup_keeps_staging_when_stop_is_unconfirmed():
    """導入の置き方: 子を止められたと確かめられないときは、一時のフォルダを消さず、最終の場所にも置かない"""
    S = setup_module()
    from slidecore import oscompat as OS
    OS.stop_reported = lambda proc, **_: (False, "止められない")          # この試験は自分のプロセスで走る
    final = tmp() / "chrome"
    check(S.run_install("chrome", writes(VERSION), final) is False, "成功にした")
    left = [p.name for p in final.parent.iterdir()]
    check(len(left) == 1 and left[0].startswith("installing-"), str(left))
