"""open-slide のデッキを、作業場所の写しから、裏のブラウザで PDF・PPTX に書き出す（`slide.py export-open-slide`・docs/adr/0064）。

利用者の作業場所には書かない。写した先で `open-slide dev` と Chrome（headless shell）を起こし、画面の Download の
メニューを押して保存する（core/web/open_slide_export.mjs）。全部の形式がそろい、子プロセスを止めてから、出力先を置き換える。

終了コード: 0=成功 / 1=書き出せなかった・時間切れ / 2=入力の誤り / 4=道具が足りない
"""
from __future__ import annotations

import argparse
import contextlib
import json
import math
import os
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from slidecore import browser as B
from slidecore import open_slide_workspace as WS
from slidecore import oscompat as OS
from slidecore import places as PL
from slidecore.codex_run import is_attempt_dir
from slidecore.open_slide_workspace import Stop
from slidecore.oserrors import describe

VERIFIED = WS.CORE_VERSION
WEB = Path(__file__).resolve().parents[1] / "web"
EXPORTER = WEB / "open_slide_export.mjs"
CONFIG_READER = WEB / "open_slide_config.mjs"
FORMATS = {"pdf": ".pdf", "pptx": ".pptx", "image-pptx": ".image.pptx"}
NAME_MAX = 255                  # ファイル名 1 つの上限（バイト。多くの OS のファイルの仕組み）
TIMEOUT = 600.0
STOP_GRACE = 5.0                # 止めるときの猶予（締め切りには含めない）
CHUNK = 1 << 20                 # 写すときに、締め切りを見る刻み
LOG_LIMIT = 64 << 20            # 子のログの合計の上限
SLOW_NOTICE = 60.0              # 書き出しをこの秒数より長く待つときは、1 回だけ知らせる
SLOW_HINT = "Web フォントを使うデッキは、フォントの埋め込みに時間がかかることがある"
USER_CONFIG = "qs-user-open-slide.config.ts"
# 写しの設定。利用者の設定を読み、エージェントを切って、Download のメニューを出す
WRAPPER = """import base from './qs-user-open-slide.config.ts';

export default async (env) => {
  const config = (typeof base === 'function' ? await base(env) : await base) ?? {};
  return {
    ...config,
    agent: { ...config.agent, enabled: false },
    build: { ...config.build, allowHtmlDownload: true },
  };
};
"""


def log(msg: str) -> None:
    with contextlib.suppress(OSError, ValueError):     # 書けなくても、後始末と元の例外を止めない
        print(msg, file=sys.stderr, flush=True)


class Terminated(BaseException):
    pass


class _Signals:
    """受けた合図の状態。held: 保留の深さ / pending: 保留中に来た / fired: 一度例外にした（後片付けに割り込ませない）。"""
    held, pending, fired = 0, False, False


@contextlib.contextmanager
def signals_raise():
    """子は別の組で起こすので、合図で黙って落ちると残る。例外にして、後片付けを通す。"""
    if threading.current_thread() is not threading.main_thread():
        yield
        return

    def raise_(signum, frame):
        if _Signals.held or _Signals.fired:
            _Signals.pending = True
            return
        _Signals.fired = True
        raise Terminated()

    _Signals.held, _Signals.pending, _Signals.fired = 0, False, False
    names = [s for s in ("SIGINT", "SIGTERM", "SIGHUP") if hasattr(signal, s)]
    old = {s: signal.signal(getattr(signal, s), raise_) for s in names}
    try:
        yield
    finally:
        for s, handler in old.items():
            signal.signal(getattr(signal, s), handler)


@contextlib.contextmanager
def deferred():
    """この間の合図は印だけ付け、抜けるときに例外にする。作ったものを後片付けの対象に登録するまでを包む。

    `SIG_IGN` や `pthread_sigmask` は使わない（子に引き継がれ、子が SIGTERM で止まらなくなる）。
    """
    _Signals.held += 1
    try:
        yield
    finally:
        _Signals.held -= 1
        if not _Signals.held and _Signals.pending and not _Signals.fired:
            _Signals.fired = True
            raise Terminated()


class Run:
    """1 回の書き出しの締め切りと、起こした子プロセス。"""

    def __init__(self, seconds: float, scratch: Path):
        self.seconds, self.scratch = seconds, scratch
        self.deadline = time.monotonic() + seconds
        self.procs: list[tuple[str, subprocess.Popen]] = []

    def left(self) -> float:
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise Stop(self.expired(), 1)
        return left

    def expired(self) -> str:
        return f"時間切れ（{self.seconds:g} 秒。--timeout で延ばせる。{SLOW_HINT}）"

    def spawn(self, name: str, cmd: list[str], cwd: Path, env: dict) -> subprocess.Popen:
        self.left()
        with open(self.scratch / f"{name}.log", "wb") as f:      # PIPE にすると、読まないうちに詰まって止まる
            with deferred():                                     # 起こしてから登録するまでに中断されると、子が残る
                try:
                    p = OS.popen_group(cmd, cwd=str(cwd), env=env, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT)
                except OSError as e:
                    raise Stop(describe(e, f"{name} を起こせない", command=True), 1)
                self.procs.append((name, p))
        return p

    def said(self, name: str, lines: int = 8) -> str:
        try:
            with open(self.scratch / f"{name}.log", "rb") as f:
                f.seek(max(0, f.seek(0, os.SEEK_END) - 4000))
                text = f.read(4000).decode("utf-8", "replace")
        except OSError:
            return ""
        return "\n".join(text.strip().splitlines()[-lines:])

    def check_logs(self, name: str) -> None:
        """出し続ける子で、ディスクを使い切らない。"""
        if sum(log_file.stat().st_size for log_file in self.scratch.glob("*.log")) > LOG_LIMIT:
            raise Stop(f"子プロセスのログが上限（{LOG_LIMIT} バイト）を超えた\n{self.said(name)}", 1)

    def wait(self, name: str, p: subprocess.Popen, slack: float = 0.0, notice: str | None = None) -> int:
        """子が終わるまで待つ。notice は、SLOW_NOTICE 秒を過ぎても終わらないときに 1 回だけ出す。"""
        now = time.monotonic()
        end, slow = now + self.left() + slack, now + SLOW_NOTICE
        while p.poll() is None:
            if notice and time.monotonic() >= slow:
                log(notice)
                notice = None
            self.check_logs(name)
            if time.monotonic() >= end:
                raise Stop(f"{self.expired()}\n{self.said(name)}", 1)
            time.sleep(0.05)
        self.check_logs(name)
        return p.returncode

    def finish(self, name: str, p: subprocess.Popen) -> None:
        """終わった子の組を、残った孫まで止めて外す。あとまで持つと、使い回された番号にシグナルを送りうる。"""
        with deferred():
            state, why = OS.stop_own(p, grace=STOP_GRACE)       # 終わった子の「確認できない」は成功
            if state == OS.FAILED:
                log(f"NG: {why}")
                raise Stop(f"{name} の子プロセスを止められなかった（PID {p.pid}）", 1)
            self.procs.remove((name, p))

    def until(self, what: str, name: str, p: subprocess.Popen, probe):
        """probe() が値を返すまで待つ。子が終わるか締め切りなら Stop。"""
        while True:
            self.check_logs(name)
            got = probe()
            if got is not None:
                return got
            if p.poll() is not None:
                raise Stop(f"{what}の前に終わった（終了コード {p.returncode}）\n{self.said(name)}", 1)
            if time.monotonic() >= self.deadline:
                raise Stop(f"時間切れ: {what}を待っていた（{self.seconds:g} 秒）\n{self.said(name)}", 1)
            time.sleep(0.05)

    def stop(self) -> bool:
        ok = True
        for name, p in reversed(self.procs):
            state, why = OS.stop_own(p, grace=STOP_GRACE)
            if state != OS.STOPPED:
                log(f"NG: {name}: {why}")
                ok = ok and state != OS.FAILED
        self.procs = []
        return ok


# --- 写し ----------------------------------------------------------------------------------

def isolated_env(scratch: Path) -> dict:
    """設定の読み込みとサーバに渡す環境。利用者の HOME や作業の置き場を使わせない。"""
    env = dict(os.environ)
    for key, name in (("HOME", "home"), ("USERPROFILE", "home"), ("XDG_CACHE_HOME", "cache"), ("XDG_CONFIG_HOME", "config"),
                      ("XDG_DATA_HOME", "data"), ("CODEX_HOME", "codex"), ("TMPDIR", "tmp"), ("TMP", "tmp"), ("TEMP", "tmp"),
                      ("OPEN_SLIDE_CACHE_DIR", "vite")):
        (scratch / name).mkdir(exist_ok=True)
        env[key] = str(scratch / name)
    return env


def inside(root: Path, key: str, value) -> Path:
    """設定の置き場（作業場所からの相対パス）。写した先で同じ場所にできない指定は断る。"""
    rel = Path(os.path.normpath(value)) if isinstance(value, str) and value else None
    if rel is None or rel.is_absolute() or rel.drive or rel.parts[:1] in ((), ("..",), ("node_modules",)):
        raise Stop(f"open-slide.config.ts の {key} が、作業場所の中のフォルダではない: {value!r}")
    return rel


def check_link(root: Path, path: Path) -> None:
    """写すものの実体が作業場所の中にあること。外を指すリンクをたどると、外の中身が出力に入りうる。"""
    if not path.resolve().is_relative_to(root):
        raise Stop(f"作業場所の外を指すリンクは写さない: {path}")


def copy_file(run: Run, root: Path, src: Path, dst: Path) -> None:
    """塊ごとに締め切りを見ながら写す。読み込み自体が返らないときは、中断できない。"""
    run.left()
    check_link(root, src)
    if not stat.S_ISREG(src.stat().st_mode):      # 名前つきパイプなどは、開くだけで止まる
        raise Stop(f"通常のファイルでないものは写せない: {src}")
    with open(src, "rb") as source, open(dst, "wb") as target:
        while chunk := source.read(CHUNK):
            run.left()
            target.write(chunk)
    shutil.copystat(src, dst)


def copy_tree(run: Run, root: Path, src: Path, dst: Path) -> None:
    check_link(root, src)
    if not src.is_dir():
        return

    def ignore(folder: str, names: list[str]) -> set[str]:
        run.left()
        # 描き手の残した候補（絵の置き場を資料の中にしたとき）は、書き出しに混ぜない
        skip = {n for n in names if n in ("node_modules", ".git") or (is_attempt_dir(n) and (Path(folder) / n).is_dir())}
        here = Path(folder).resolve()
        for name in set(names) - skip:
            entry = Path(folder) / name
            check_link(root, entry)
            if entry.is_dir() and here.is_relative_to(entry.resolve()):
                raise Stop(f"上のフォルダを指すリンクは写せない: {entry}")
        return skip

    shutil.copytree(src, dst, dirs_exist_ok=True, ignore=ignore,
                    copy_function=lambda a, b: copy_file(run, root, Path(a), Path(b)))


def link_modules(run: Run, source: Path, modules: Path) -> None:
    """source の中身を 1 つずつ modules にリンクする。scope（`@…`）は実フォルダにして、その中身を 1 つずつ。

    ドットで始まるもの（書き込まれるキャッシュや状態）は持ち込まない。先にあるものが勝つ。
    """
    for entry in sorted(source.iterdir()) if source.is_dir() else []:
        run.left()
        to = modules / entry.name
        if entry.name.startswith(".") or not entry.exists():
            continue
        if entry.name.startswith("@") and entry.is_dir():
            to.mkdir(exist_ok=True)
            link_modules(run, entry, to)
        elif not os.path.lexists(to):
            OS.link_entry(entry.resolve(), to)


def copy_workspace(run: Run, root: Path, core: Path, node: str, deck_id: str, env: dict) -> Path:
    copy = run.scratch / "workspace"
    modules = copy / "node_modules"
    modules.mkdir(parents=True)
    try:
        copy_file(run, root, root / "package.json", copy / "package.json")
        copy_file(run, root, root / "open-slide.config.ts", copy / USER_CONFIG)
        (copy / "open-slide.config.ts").write_text(WRAPPER, encoding="utf-8", newline="\n")
        # 作業場所の node_modules が先。core が上のフォルダにある作り（workspaces）は、そちらで足りない分を足す
        for source in (root / "node_modules", core.parents[2]):
            link_modules(run, source, modules)
    except OSError as e:
        raise Stop(describe(e, "作業場所を写せない"), 1)

    result = run.scratch / "dirs.json"
    p = run.spawn("config", [node, str(CONFIG_READER), str(core), str(copy), str(result)], copy, env)
    code = run.wait("config", p)
    run.finish("config", p)
    if code != 0 or not result.is_file():
        raise Stop("open-slide.config.ts を読み込めない（写すのは package.json・設定・slides・themes・assets だけ。"
                   f"ほかのファイルを import していると読めない）\n{run.said('config')}", 1)
    dirs = {k: inside(root, k, v) for k, v in json.loads(result.read_text(encoding="utf-8")).items()}
    if not any((root / dirs["slidesDir"] / deck_id / f"index.{x}").is_file() for x in ("tsx", "jsx", "ts", "js")):
        raise Stop(f"デッキが無い: {root / dirs['slidesDir'] / deck_id}")
    try:
        for rel in dirs.values():
            copy_tree(run, root, root / rel, copy / rel)
    except (OSError, shutil.Error) as e:
        raise Stop(describe(e, "作業場所を写せない"), 1)
    return copy


# --- サーバと Chrome -------------------------------------------------------------------------

def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server(run: Run, copy: Path, node: str, env: dict) -> str:
    cmd = [node, f"node_modules/{WS.CORE_NAME}/bin.js", "dev", "-p", str(free_port())]
    p = run.spawn("server", cmd, copy, env)

    def port():
        try:                # 写しは自分だけのもの。ここに書かれるのは、起こしたサーバが実際に取った番号
            return int(json.loads((copy / "node_modules" / ".open-slide" / "server.json").read_text(encoding="utf-8"))["port"])
        except (OSError, ValueError, KeyError, TypeError):
            return None

    url = f"http://localhost:{run.until('サーバの起動', 'server', p, port)}/"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def answered():
        try:
            with opener.open(url, timeout=min(2.0, max(0.1, run.deadline - time.monotonic()))) as r:
                return True if r.status == 200 else None
        except OSError:
            return None

    run.until("サーバの応答", "server", p, answered)
    return url


def start_chrome(run: Run, chrome: str) -> str:
    profile = run.scratch / "profile"
    profile.mkdir()
    cmd = [chrome, "--headless", "--remote-debugging-port=0", f"--user-data-dir={profile}", "--no-first-run",
           "--no-default-browser-check", "--no-sandbox", "--window-size=1600,1000", "--use-mock-keychain",
           "--password-store=basic", "--disable-background-networking", "--disable-background-timer-throttling",
           "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding", "--disable-breakpad",
           "--disable-crash-reporter", "--disable-extensions", "--disable-sync", "--font-render-hinting=none",
           "--force-color-profile=srgb", "about:blank"]
    p = run.spawn("chrome", cmd, run.scratch, dict(os.environ))       # HOME は分けない（利用者の字体が見えなくなる）

    def endpoint():
        try:
            lines = (profile / "DevToolsActivePort").read_text(encoding="utf-8").split()
        except OSError:
            return None
        return f"ws://127.0.0.1:{lines[0]}{lines[1]}" if len(lines) >= 2 else None

    return run.until("Chrome の起動", "chrome", p, endpoint)


# --- 書き出し --------------------------------------------------------------------------------

def check_version(core: Path) -> None:
    try:
        version = json.loads(core.read_text(encoding="utf-8")).get("version")
    except (OSError, ValueError, AttributeError):
        version = None
    if version != VERIFIED:
        log(f"警告: {WS.CORE_NAME} {version or '（版が読めない）'} は確かめていない（確かめた版は {VERIFIED}）。"
            "書き出した中身を見る")


def check_names(deck_id: str, formats: list[str]) -> None:
    """出力のファイル名が OS の上限を超えるなら、書き出す前に止める（一部の形式だけ置き換わるのを防ぐ）。

    一時のファイル名は長さが固定なので、見るのは最後の名前だけ。名前は利用者が付けたものなので、縮めない。
    """
    longest = max(len(os.fsencode(FORMATS[f])) for f in formats)
    size = len(os.fsencode(deck_id))
    if size + longest > NAME_MAX:
        raise Stop(f"デッキの ID が長すぎる（{size} バイト）。出力のファイル名は {NAME_MAX} バイトまでなので、"
                   f"この形式の指定では ID を {NAME_MAX - longest} バイトまでにする")


def export(root: Path, core: Path, node: str, deck_id: str, out: Path, formats: list[str], seconds: float) -> None:
    check_names(deck_id, formats)
    missing = B.missing(B.core_cfg())
    if missing:
        raise Stop(f"{'・'.join(missing)}\n{B.SETUP_HINT}", 4)
    chrome = B.chrome(B.core_cfg())[0]
    check_version(core)
    final = {f: out / f"{deck_id}{FORMATS[f]}" for f in formats}
    for to in final.values():
        if to.is_dir():
            raise Stop(f"出力先に同じ名前のフォルダがある: {to}")
    temps: dict[str, Path] = {}
    scratch = run = None

    def cleanup() -> None:
        with deferred():                                   # 後片付けの途中で割り込ませない
            if run:
                run.stop()
            for t in temps.values():
                with contextlib.suppress(OSError):
                    OS.unlink(t)
            if scratch:
                shutil.rmtree(scratch, ignore_errors=True)

    try:
        try:
            with deferred():
                scratch = Path(tempfile.mkdtemp(prefix="qs-open-slide-export-")).resolve()
                run = Run(seconds, scratch)
            for f in formats:
                with deferred():
                    fd, name = tempfile.mkstemp(prefix=".qs-", suffix=".tmp", dir=out)
                    os.close(fd)
                    temps[f] = Path(name)
            env = isolated_env(scratch)
            copy = copy_workspace(run, root, core, node, deck_id, env)
            url = start_server(run, copy, node, env)
            endpoint = start_chrome(run, str(chrome))
            job = scratch / "job.json"
            job.write_text(json.dumps({"endpoint": endpoint, "url": f"{url}s/{deck_id}", "timeoutMs": int(run.left() * 1000),
                                       "downloads": str(scratch / "downloads"),
                                       "outputs": [{"format": f, "path": str(temps[f])} for f in formats]}), encoding="utf-8")
            p = run.spawn("export", [node, str(EXPORTER), str(job)], scratch, B.child_env(B.core_cfg()))
            notice = f"書き出しに時間がかかっている（締め切りは {seconds:g} 秒）。{SLOW_HINT}"
            if run.wait("export", p, slack=2.0, notice=notice) != 0:          # 猶予は、失敗の文を受け取るため
                raise Stop(f"書き出せなかった\n{run.said('export')}", 1)
            run.left()                                         # 締め切りを過ぎた成功は公開しない。止める時間は含めない
            if not all(t.stat().st_size for t in temps.values()):
                raise Stop("書き出した中身が空", 1)
            with deferred():          # 途中で中断すると、後片付けが回収済みの番号にもう一度シグナルを送る
                stopped = run.stop()
            if not stopped:
                raise Stop("子プロセスを止められなかったので、出力先は置き換えない", 1)
            with deferred():                                   # 置き換えは途中で切らない
                try:
                    replace(temps, final)
                except Stop as e:
                    if _Signals.pending:                       # 合図の例外に上書きされても、どれを置き換えたかは出す
                        log(f"NG: {e}")
                    raise
                if _Signals.pending:
                    log("合図を受けたが、出力の置き換えは最後まで済んだ")
        finally:
            cleanup()
    except Terminated:
        cleanup()            # 後片付けに入る直前の合図で飛ばされた分。2 度呼んでも害はない
        raise


def replace(temps: dict[str, Path], final: dict[str, Path]) -> None:
    mask = os.umask(0)
    os.umask(mask)
    done: list[str] = []
    for f, to in final.items():
        try:
            os.chmod(temps[f], (to.stat().st_mode & 0o777) if to.exists() else 0o666 & ~mask)
            OS.replace(temps[f], to)
        except OSError as e:
            already = "・".join(done) or "なし"
            why = describe(e, f"{to.name} を置き換えられない")
            raise Stop(f"{why}\n置き換え済み: {already}", 1)
        done.append(str(to))


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="slide.py export-open-slide",
                                 description="open-slide のデッキを PDF・PPTX に書き出す（作業場所の写しから。作業場所には書かない）")
    ap.add_argument("--workspace", help="open-slide の作業場所（package.json と open-slide.config.ts のあるフォルダ。省けば Quick Slide の既定の場所）")
    ap.add_argument("--deck", required=True, help="デッキの ID")
    ap.add_argument("--out", required=True, help="出力先のフォルダ（無ければ作る）")
    ap.add_argument("--format", action="append", choices=list(FORMATS),
                    help="pdf・pptx（編集できる形）・image-pptx（ページを画像にした形）。繰り返せる。省けば 3 つ全部")
    ap.add_argument("--timeout", type=float, default=TIMEOUT, help=f"締め切り（秒。既定 {TIMEOUT:g}。止める時間は含まない）")
    return ap


def main(argv: list[str] | None = None) -> int:
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", newline="\n")
    try:
        a = parser().parse_args(argv)
    except SystemExit as e:
        return int(e.code or 0)
    formats = [f for f in FORMATS if f in (a.format or FORMATS)]
    try:
        if not (math.isfinite(a.timeout) and a.timeout > 0):
            raise Stop("--timeout は 0 より大きい秒数")
        workspace = a.workspace
        if workspace is None:
            default = PL.open_slide_workspace()
            if not default.is_dir():
                raise Stop("open-slide の作業場所がありません。slide.py open-slide で作ってください。", 4)
            workspace = str(default)
        root, core, node = WS.check(workspace, a.deck)
        check_names(a.deck, formats)
        out = Path(a.out).expanduser().resolve()
        if out.is_relative_to(root / "node_modules"):
            raise Stop("出力先を node_modules の中にはできない")
        try:
            out.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise Stop(describe(e, "出力先のフォルダを作れない", out))
        with signals_raise():
            export(root, core, node, a.deck, out, formats, a.timeout)
    except Stop as e:
        log(f"NG: {e}")
        return e.rc
    except OSError as e:
        log(f"NG: {describe(e, '書き出せなかった')}")
        return 1
    except (KeyboardInterrupt, Terminated):
        log("NG: 中断した")
        return 1
    for f in formats:
        print(out / f"{a.deck}{FORMATS[f]}")
    return 0
