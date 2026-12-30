"""open-slide の作業場所を作り、dev を起こして開き、止める（docs/adr/0063）。標準ライブラリだけで書く。

    slide.py open-slide [--port N] [--no-open]   作業場所が無ければ作り、起きていなければ起こして、開く
    slide.py open-slide --stop                   この命令が起こしたサーバを止める

置き場は `places.open_slide_root()` の下: `workspace/`（作業場所）・`server-record.json`（起こした記録）・
`lock`・`install.log`・`server.log`。

終了コード: 0=できた（--stop で動いていないときも）/ 1=導入・起動・停止の失敗 / 2=引数の誤り /
4=道具（Node・npm）か作業場所が足りない
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import hashlib
import http.client
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

from . import clidirs as CLI
from . import oscompat as OS
from . import places as PL
from .oserrors import describe

# --- 取得先と版（変えるときはここだけ）---------------------------------------------------------
# `@open-slide/core` は公開の npm から取らず、同梱の `open-slide/` を作業場所で `npm pack` して入れる（docs/adr/0066）。
# 版を変えるときは、ここと `open-slide/package.json` をそろえる
CORE_NAME = "@open-slide/core"
CORE_VERSION = "2.6.0"
CLI_SPEC = "@open-slide/cli@2.0.1"
CORE_TARBALL = f"open-slide-core-{CORE_VERSION}.tgz"     # npm pack が付ける名前
CORE_DEPENDENCY = f"file:{CORE_TARBALL}"                 # 作業場所の中の相対の指定（作業場所を移しても入れ直せる）
# 配布元。スキルはシンボリックリンク越しにも使われるので、このファイルの実体の場所から求める
CORE_SOURCE = Path(__file__).resolve().parents[2] / "open-slide"
# @open-slide/core 2.6.0 の engines（^20.19.0 || >=22.12.0）。(下限, この版より下。None は上限なし)
NODE_RANGES = (((20, 19, 0), (21, 0, 0)), ((22, 12, 0), None))
# -------------------------------------------------------------------------------------------

DEFAULT_PORT = 4970
START_TIMEOUT = 90          # サーバが応答するまで待つ上限（秒）
INIT_TIMEOUT = 300
INSTALL_TIMEOUT = 600
STOP_TIMEOUT = 10
LOCK_TIMEOUT = INIT_TIMEOUT + INSTALL_TIMEOUT + START_TIMEOUT + 60
ATTEMPTS = 3                # ポートを替えて起こし直す回数
HOSTS = ("127.0.0.1", "::1")

NODE_MESSAGE = "Node.js 20.19 以降の 20 系、または 22.12 以降を入れてください。"
NODE_MISSING = f"Node.js が見つかりません。{NODE_MESSAGE}"
NPM_MESSAGE = "npm を含む Node.js を入れてください。"
RESTART_MESSAGE = "起動中のサーバを確認できません。`--stop` で止めてから開き直してください。"
NOT_RUNNING = "動いていません"
# 新しく作る作業場所の案内文に足す 1 行（docs/adr/0065）。印があれば足さない。版で変わる実行ファイルの場所は書かない
CHECK_MARK = "<!-- quick-slide:open-slide-check -->"
CHECK_NOTE = ("ページを書いた・直したあとは、検査を流して、出た物を直してから渡す"
              f"（Quick Slide の入口のスキルの手順に従う）。 {CHECK_MARK}")
CHECK_SKIPPED = ("案内: 作業場所の案内文に検査手順を追記できませんでした。"
                 "ページを書いた・直した後は Quick Slide の入口のスキルの検査手順に従ってください。")
DECK_ID = re.compile(r"[A-Za-z0-9_-]+")
STAGING_PREFIX = "creating-"
STAGING_NAME = re.compile(STAGING_PREFIX + r"[a-z0-9_]{8}")     # tempfile.mkdtemp が付ける形
STAGING_MARK = ".quick-slide-staging"       # この道具が作った一時のフォルダの印
CONFIG_AT = re.compile(r"(OpenSlideConfig\s*=\s*\{)")

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # localhost はプロキシを通さない


class Problem(Exception):
    def __init__(self, message: str, rc: int = 1):
        super().__init__(message)
        self.rc = rc


class Stop(Problem):
    """デッキを扱う口（`image_slide.py open-slide`・`slide.py export-open-slide`）の失敗。既定は入力の誤り（rc=2）。"""

    def __init__(self, message: str, rc: int = 2):
        super().__init__(message, rc)


def say(line: str) -> None:
    print(line, flush=True)


# --- 道具 ----------------------------------------------------------------------------------

def node_ok(version: str) -> bool:
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", version.strip())
    if not m:
        return False
    v = tuple(int(x) for x in m.groups())
    return any(low <= v and (high is None or v < high) for low, high in NODE_RANGES)


def node_version(node: str) -> str:
    """`node --version` の出力。調べられなければ空。"""
    try:
        r = subprocess.run([node, "--version"], stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8",
                           errors="replace", timeout=30, env=_env())
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _unfit(version: str) -> str:
    return f"この Node.js（{version or '版が分かりません'}）では動きません。{NODE_MESSAGE}"


def check_node() -> str:
    node = CLI.which("node")
    if not node:
        raise Problem(NODE_MISSING, 4)
    version = node_version(node)
    if not node_ok(version):
        raise Problem(_unfit(version), 4)
    return node


def _npm_tools() -> tuple[str, str]:
    npm, npx = CLI.which("npm"), CLI.which("npx")
    if not (npm and npx):
        raise Problem(NPM_MESSAGE, 4)
    return npm, npx


def _env() -> dict[str, str]:
    return CLI.with_search_path(os.environ)


# --- 作業場所 --------------------------------------------------------------------------------

def _needed(ws: Path) -> tuple[Path, ...]:
    core = ws / "node_modules" / "@open-slide" / "core"
    return (ws / "package.json", ws / "open-slide.config.ts", core / "package.json", core / "bin.js")


def workspace_status(base: Path | None = None) -> tuple[str, str]:
    """('missing'|'ok'|'ng', 説明)。何も書かない。版は定数と比べない（後から上げた版も使える）。"""
    ws = PL.open_slide_workspace(base)
    if not ws.exists() and not ws.is_symlink():
        return "missing", str(ws)
    lack = [p.relative_to(ws).as_posix() for p in _needed(ws) if not p.is_file()]
    if lack:
        return "ng", "・".join(lack)
    return "ok", str(ws)


def _incomplete(ws: Path, lack: str) -> Problem:
    return Problem(f"作業場所が不完全です（{lack}）。内容を確認してください。（{ws}）", 4)


@contextlib.contextmanager
def _locked(base: Path | None, gave_up: str = "別の実行が終わりません。しばらくしてから、もう一度実行してください。"):
    """作る・起こす・止めるを 1 つずつにする。ロックはプロセスが落ちれば OS が外す。"""
    root = PL.open_slide_root(base)
    root.mkdir(parents=True, exist_ok=True)
    fd = os.open(root / "lock", os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600)
    try:
        deadline = time.monotonic() + LOCK_TIMEOUT
        told = False
        while not OS.lock_nowait(fd):
            if not told:
                told = True
                if PL.open_slide_workspace(base).exists():
                    say("別の実行が処理中です。終わるまで待ちます。")
                else:
                    say("別の実行が導入中です。終わるまで待ちます。")
            if time.monotonic() > deadline:
                raise Problem(gave_up)
            time.sleep(0.2)
        yield
    finally:
        os.close(fd)


def _run_step(cmd: list[str], cwd: Path, log: Path, timeout: float, message: str | None = None) -> None:
    """導入の 1 段。問いには答えない（標準入力は閉じる）。出力はログへ。時間切れ・中断では孫ごと止める。"""
    failed = Problem(f"{message or 'open-slide の導入に失敗しました。通信を確認して、もう一度実行してください。'}（ログ: {log}）")
    with log.open("ab") as out:
        try:
            proc = OS.popen_group(cmd, cwd=cwd, env=_env(), stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT)
        except OSError:
            raise failed
        done = False
        try:
            rc = proc.wait(timeout=timeout)
            done = True
        except subprocess.TimeoutExpired:
            raise failed
        finally:
            _, stuck = OS.stop_reported(proc, done=done)
    if rc != 0:
        raise failed
    if stuck:
        raise Problem(f"{stuck}（ログ: {log}）")


def _configure(config: Path) -> None:
    """標準の init の設定に、日本語の画面（`locale: ja`）を足す。入れる場所が 1 つに決まらなければ失敗。
    ほかの設定は触らない（画面のエージェント欄は open-slide のまま）。"""
    failed = Problem("open-slide.config.ts に locale を入れる場所が見つかりません。")
    try:
        text = config.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        raise failed
    if len(CONFIG_AT.findall(text)) != 1 or re.search(r"\blocale\s*:|\bja\b", text):
        raise failed
    added = "\n  locale: ja,"
    empty = re.compile(CONFIG_AT.pattern + r"\s*\}")
    if empty.search(text):
        text = empty.sub(lambda m: m.group(1) + added + "\n}", text)
    else:
        text = CONFIG_AT.sub(lambda m: m.group(1) + added, text)
    line = "import { ja } from '@open-slide/core/locale';\n"
    imports = list(re.finditer(r"^import [^\n]*;\r?\n", text, re.M))
    at = imports[-1].end() if imports else 0
    config.write_bytes((text[:at] + line + text[at:]).encode("utf-8"))


def _remove_sample(stage: Path) -> None:
    """作ったばかりの（確定前の）一時の場所から、init の見本のデッキを消す。slides/ は残す。"""
    sample = stage / "slides" / "getting-started"
    if sample.is_dir() and not sample.is_symlink():
        shutil.rmtree(sample)
    (stage / "slides").mkdir(exist_ok=True)


def _add_check_note(stage: Path) -> bool:
    """確定前の作業場所の案内文（AGENTS.md と、別の実体の CLAUDE.md）の末尾に 1 行足す。足せなかった物があれば True。

    案内文の形が想定と違っても、導入は止めない。2 つは別々に扱い、足せる方には足す。追記だけなので、元の中身は切り詰めない。
    AGENTS.md はリンクを追わない。CLAUDE.md のリンクは、行き先が一時の場所の中の通常のファイルのときだけ追う。
    """
    agents, claude = stage / "AGENTS.md", stage / "CLAUDE.md"
    skipped = noted = False                               # noted: AGENTS.md の実体に 1 行がある
    for note in (agents, claude):
        try:
            if note == claude:
                if not os.path.lexists(claude):
                    continue                              # 無くてよい
                target = claude.resolve()
                if not (target.is_relative_to(stage.resolve()) and target.is_file()):
                    skipped = True
                    continue
                if noted and os.path.samefile(agents, target):
                    continue                              # 同じ実体に、もう 1 行がある
            elif agents.is_symlink() or not agents.is_file():
                skipped = True
                continue
            else:
                target = agents
            data = target.read_bytes()
            if CHECK_MARK.encode("utf-8") not in data:
                gap = b"" if not data or data.endswith(b"\n") else b"\n"
                with target.open("ab") as out:
                    out.write(gap + f"\n{CHECK_NOTE}\n".encode("utf-8"))
            noted = noted or note == agents
        except (OSError, RuntimeError):                   # RuntimeError は、輪になったリンクの resolve()
            skipped = True
    return skipped


def _check_source() -> None:
    """同梱の配布元が、入れる版のものであること。合わなければ、公開の版に切り替えずに止まる。"""
    try:
        manifest = json.loads((CORE_SOURCE / "package.json").read_text(encoding="utf-8"))
        ok = (manifest["name"], manifest["version"]) == (CORE_NAME, CORE_VERSION)
    except (OSError, ValueError, KeyError, TypeError):
        ok = False
    if not ok:
        raise Problem(f"同梱の open-slide（{CORE_NAME} {CORE_VERSION}）が見つかりません。"
                      f"Quick Slide を更新するか、入れ直してください。（{CORE_SOURCE}）")


def _pack(npm: str, stage: Path, log: Path) -> str:
    """同梱の open-slide を作業場所の中に 1 つの配布ファイルにし、その SHA-512（lock の integrity の形）を返す。"""
    message = "同梱の open-slide から配布ファイルを作れませんでした。Quick Slide を入れ直してください。"
    _run_step([npm, "pack", "--ignore-scripts", "--pack-destination", str(stage), str(CORE_SOURCE)],
              stage, log, INSTALL_TIMEOUT, message)
    try:
        data = (stage / CORE_TARBALL).read_bytes()
    except OSError:
        raise Problem(f"{message}（ログ: {log}）")
    return "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode("ascii")


def _verify(ws: Path, integrity: str) -> None:
    """作ったばかりの作業場所を確かめる（版の一致を見るのは、作るときだけ）。"""
    try:
        deps = json.loads((ws / "package.json").read_text(encoding="utf-8"))["dependencies"]
        locked = json.loads((ws / "package-lock.json").read_text(encoding="utf-8"))["packages"][f"node_modules/{CORE_NAME}"]
        core = ws / "node_modules" / "@open-slide" / "core"
        installed = json.loads((core / "package.json").read_text(encoding="utf-8"))["version"]
        ok = (deps[CORE_NAME] == CORE_DEPENDENCY and locked["resolved"] == CORE_DEPENDENCY
              and locked["integrity"] == integrity and installed == CORE_VERSION and (core / "bin.js").is_file()
              and (ws / "open-slide.config.ts").is_file())
    except (OSError, ValueError, KeyError, TypeError):
        ok = False
    if not ok:
        raise Problem(f"open-slide の導入に失敗しました（{CORE_NAME} {CORE_VERSION} がそろいません）。")


def _commit(stage: Path, ws: Path) -> bool:
    """できた作業場所を ws に置く。ws に何かがあれば（空のフォルダでも）置き換えずに False。"""
    try:
        OS.rename_new(stage, ws)
    except FileExistsError:
        return False
    except OS.RenameUnsupported:
        raise Problem("この場所では、作業場所を置き換えずに確定できません。環境変数 QUICK_SLIDE_HOME で別の場所を指してください。")
    except OSError:
        if ws.exists():
            return False
        raise
    return True


def _mark(name: str) -> bytes:
    return f"quick-slide open-slide staging\n{name}\n".encode("utf-8")


def _real_dir(path: Path) -> bool:
    junction = getattr(os.path, "isjunction", lambda p: False)
    return path.is_dir() and not path.is_symlink() and not junction(path)


def _remove_staging(path: Path) -> None:
    """導入の一時のフォルダを消す。名前の形が合う本物のフォルダだけ。中身があるときは、中身の一致する印があり、
    直下に印と workspace/ のほかに何も無いときに限る（利用者の同じ名前のフォルダは、中身があれば消さない）。
    空なら印が無くても rmdir する（失われる物が無い）。workspace/ → 印 → フォルダの順なので、途中で失敗しても
    残るのは印のあるフォルダか空のフォルダで、次の回にやり直せる。消せなくても例外にしない。"""
    mark, stage = path / STAGING_MARK, path / "workspace"
    with contextlib.suppress(OSError):
        if not (STAGING_NAME.fullmatch(path.name) and _real_dir(path)):
            return
        if not any(path.iterdir()):
            path.rmdir()
            return
        if not (not mark.is_symlink() and mark.is_file() and mark.read_bytes() == _mark(path.name)
                and {p.name for p in path.iterdir()} <= {STAGING_MARK, stage.name}):
            return
        if os.path.lexists(stage):
            if not _real_dir(stage):
                return
            shutil.rmtree(stage)
        mark.unlink()
        path.rmdir()


def _sweep(base: Path | None) -> None:
    """途中で終わった導入の一時のフォルダ（open-slide/ の直下）を消す。ロックの中で呼ぶ（いま作っている実行は無い）。"""
    with contextlib.suppress(OSError):
        for path in PL.open_slide_root(base).iterdir():
            _remove_staging(path)


def _ensure_locked(base: Path | None) -> Path:
    _sweep(base)
    ws = PL.open_slide_workspace(base)
    status, detail = workspace_status(base)
    if status == "ok":
        return ws
    if status == "ng":
        raise _incomplete(ws, detail)
    check_node()
    npm, npx = _npm_tools()
    _check_source()
    root = PL.open_slide_root(base)
    say(f"open-slide を {ws} に導入します（初回は 20〜30 秒ほど。回線しだいでは数分かかります）。")
    log = root / "install.log"
    log.write_bytes(b"")
    staging = Path(tempfile.mkdtemp(prefix=STAGING_PREFIX, dir=root))
    try:
        (staging / STAGING_MARK).write_bytes(_mark(staging.name))
        stage = staging / "workspace"
        _run_step([npx, "--yes", CLI_SPEC, "init", stage.name, "--no-install", "--no-git"], staging, log, INIT_TIMEOUT)
        if not (stage / "package.json").is_file():
            raise Problem(f"open-slide の導入に失敗しました。（ログ: {log}）")
        _configure(stage / "open-slide.config.ts")
        _remove_sample(stage)
        integrity = _pack(npm, stage, log)
        _run_step([npm, "install", "--no-audit", "--no-fund", "--save-exact", f"./{CORE_TARBALL}"], stage, log, INSTALL_TIMEOUT)
        _verify(stage, integrity)
        skipped = _add_check_note(stage)
        if not _commit(stage, ws):                # 待っている間に、ほかが置いた
            status, detail = workspace_status(base)
            if status != "ok":
                raise _incomplete(ws, detail)
        elif skipped:                             # 知らせるのは、自分の作った物が作業場所になったときだけ
            print(CHECK_SKIPPED, file=sys.stderr, flush=True)
    finally:
        _remove_staging(staging)
    return ws


def ensure_workspace(base: Path | None = None) -> Path:
    """作業場所を返す。無ければ作る。あれば何も書かない（不完全なら直さずに止まる）。"""
    status, detail = workspace_status(base)
    ws = PL.open_slide_workspace(base)
    if status == "ok":
        return ws
    if status == "missing":      # ng はロックの中で見る（ほかが確定している途中かもしれない）
        check_node()             # 何かを作る前に調べる
        _npm_tools()
    with _locked(base):
        return _ensure_locked(base)


# --- デッキを扱う口の、作業場所の確かめ ---------------------------------------------------------

def check(path: str, deck_id: str) -> tuple[Path, Path, str]:
    """(作業場所の実パス, @open-slide/core の package.json, node)。利用者の作業場所も受ける。設定は実行せず、何も書かない。"""
    from . import browser as B           # node の指定（HTML_SLIDE_NODE・設定）は、描く側と同じ所で決める

    if not DECK_ID.fullmatch(deck_id):
        raise Stop(f"デッキの ID は英数字と - と _ だけ: {deck_id!r}")
    root = Path(path).expanduser().resolve()
    try:
        if not (root / "package.json").is_file():        # 名前つきパイプは、読むだけで止まる
            raise OSError
        package = json.loads((root / "package.json").read_text(encoding="utf-8"))
        declared = {**(package.get("dependencies") or {}), **(package.get("devDependencies") or {})}
    except (OSError, ValueError, AttributeError, TypeError):
        raise Stop(f"open-slide の作業場所ではない（package.json が読めない）: {root}")
    if CORE_NAME not in declared or not (root / "open-slide.config.ts").is_file():
        raise Stop(f"open-slide の作業場所ではない（{CORE_NAME} の依存と open-slide.config.ts が要る）: {root}")
    core = next((q.resolve() for base in (root, *root.parents)
                 if (q := base / "node_modules" / CORE_NAME / "package.json").is_file()), None)
    if core is None:
        raise Stop(f"作業場所に {CORE_NAME} が入っていない（npm install を済ませる）: {root}", 4)
    node = B.node()[0]
    if not node:
        raise Stop("node が見つからない（Node を入れる。場所は HTML_SLIDE_NODE でも指せる）", 4)
    version = node_version(node)
    if not node_ok(version):
        raise Stop(_unfit(version), 4)
    return root, core, node


# --- サーバを見分ける --------------------------------------------------------------------------

def _server_file(ws: Path) -> Path:
    return ws / "node_modules" / ".open-slide" / "server.json"


def _read_server(ws: Path) -> dict | None:
    try:
        info = json.loads(_server_file(ws).read_text(encoding="utf-8"))
        port, pid, token = info["port"], info["pid"], info["token"]
        url = info.get("url")
        if url:
            u = urllib.parse.urlsplit(url)
            if u.hostname not in ("localhost", *HOSTS) or u.port != port:
                return None
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    if type(port) is not int or not 0 < port < 65536 or type(pid) is not int or not isinstance(token, str) or not token:
        return None
    return info


def _accepts(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=1):
            return True
    except OSError:          # ::1 の無い機械も「空き」
        return False


def _get(host: str, port: int, path: str) -> bytes | None:
    name = f"[{host}]" if ":" in host else host
    try:
        with _OPENER.open(f"http://{name}:{port}{path}", timeout=5) as r:
            return r.read(1_000_000) if r.status == 200 else None
    except (OSError, ValueError, urllib.error.URLError, http.client.HTTPException):
        return None


def _answers(ws: Path, host: str, port: int, token: str) -> bool:
    """その口が、この作業場所の open-slide の画面か（画面が 200 で、作業場所の server.json を同じ token で返す）。"""
    path = "/@fs/" + urllib.parse.quote(_server_file(ws).as_posix().lstrip("/"), safe="/:")
    body = _get(host, port, path)
    try:
        if body is None or json.loads(body.decode("utf-8"))["token"] != token:
            return False
    except (ValueError, KeyError, TypeError):
        return False
    return _get(host, port, "/") is not None


def _probe(ws: Path, info: dict) -> tuple[list[str], list[str]]:
    """(自分の作業場所だと答えた口, つながるが違う口)。localhost はどちらの口にもつながりうるので両方を見る。"""
    mine, other = [], []
    for host in HOSTS:
        if _accepts(host, info["port"]):
            (mine if _answers(ws, host, info["port"], info["token"]) else other).append(host)
    return mine, other


def _confirm(ws: Path) -> tuple[dict, list[str], list[str]] | None:
    """server.json を読む → 問い合わせる → 読み直して全項目を比べる。変わっていたらやり直す。"""
    for _ in range(3):
        info = _read_server(ws)
        if info is None:
            return None
        mine, other = _probe(ws, info)
        if _read_server(ws) == info:
            return info, mine, other
    return None


def identify_server(ws: Path) -> tuple[dict, list[str]] | None:
    """作業場所の server.json が指すサーバが、いま本当にこの作業場所の画面なら (server.json, 答えた口)。"""
    found = _confirm(ws)
    if found is None:
        return None
    info, mine, other = found
    return (info, mine) if mine and not other else None


# --- 起こした記録 -----------------------------------------------------------------------------

def _record_file(base: Path | None) -> Path:
    return PL.open_slide_root(base) / "server-record.json"


def _write_record(base: Path | None, record: dict) -> None:
    path = _record_file(base)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")
    OS.replace(tmp, path)


def _read_record(base: Path | None) -> dict | None:
    try:
        record = json.loads(_record_file(base).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return record if isinstance(record, dict) else None


def _entries(record: dict) -> list[dict]:
    """記録してある親と子。"""
    children = record.get("children")
    every = (record, *(children if isinstance(children, list) else ()))
    return [e for e in every if isinstance(e, dict) and type(e.get("pid")) is int and e["pid"] > 1]


def _same_process(entry: dict) -> bool:
    """PID と開始時刻が、記録のとおりか。"""
    start = OS.process_start(entry["pid"])
    return start is not None and start == entry.get("start")


def _leftover(record: dict, ws: Path) -> str | None:
    """開くときの判定: 記録のサーバがまだ居るかもしれないなら、案内に出す番号。二重に起こさないためだけに使い、
    信号を送る根拠にはしない。"""
    for e in _entries(record):          # 組の番号が変わっていても、居るとみなす
        if OS.pid_alive(e["pid"]) and _same_process(e):
            return f"PID {e['pid']}"
    pgid = record.get("pgid")
    if type(pgid) is not int or pgid <= 1 or not OS.group_alive(pgid):
        return None
    leader = OS.pid_alive(pgid)
    if leader and record.get("start") is not None:
        now = OS.process_start(pgid)
        if now is not None and now != record["start"]:
            return None                 # 組の番号は使い回された（古い記録）
    members = OS.group_members(pgid)
    if members is None:
        return None if leader else f"組 {pgid}"
    for pid, command in members:
        if f"{ws}{os.sep}" in command:
            return f"PID {pid}"
    return f"PID {members[0][0]}" if members and not leader else None


def _record_state(record: dict, ws: Path) -> str:
    """止めてよいか。'match'（記録の PID・開始時刻・組の番号がすべて一致）/ 'dead'（残っていない）/ 'mismatch'（照合できない）。"""
    pgid = record.get("pgid")
    entries = _entries(record)
    if not entries or type(pgid) is not int or pgid <= 1:
        return "mismatch"
    alive = [e for e in entries if OS.pid_alive(e["pid"])]
    if any(_same_process(e) and OS.process_group(e["pid"]) == pgid for e in alive):
        return "match"
    if alive or _leftover(record, ws) is not None:
        return "mismatch"
    return "dead"


def _starting_left(record: dict | None) -> float | None:
    """PID を書く前に終わった起動の記録なら、server.json を待つ残りの秒数（過ぎていれば 0 以下）。"""
    if not record or "pid" in record or not isinstance(record.get("starting"), (int, float)):
        return None
    return min(record["starting"] + START_TIMEOUT - time.time(), START_TIMEOUT)


def _terminate(record: dict, ws: Path, proc: subprocess.Popen | None = None) -> bool:
    """記録の組を止める。どの信号も、直前に自分の組と確かめてから送る。組が空になれば True。

    proc は、この命令が起こして、まだ後始末していない親（生きていても終わっていても、その間は PID と組の番号が使い回されない）。
    """
    pgid = record["pgid"]

    def ours() -> bool:
        return (proc is not None and proc.returncode is None) or _record_state(record, ws) == "match"

    def gone() -> bool:
        if proc is not None:
            proc.poll()
        return not OS.group_alive(pgid)

    for force in (False, True):
        if ours():
            OS.signal_group(pgid, force=force)
        if _wait(gone, STOP_TIMEOUT):
            return True
    return gone()


# --- 起こす ---------------------------------------------------------------------------------

def _port_free(port: int) -> bool:
    return not any(_accepts(host, port) for host in HOSTS)


def _free_port() -> int:
    for _ in range(20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        if _port_free(port):
            return port
    raise Problem("空いているポートが見つかりません。")


def _note_children(base: Path | None, record: dict) -> None:
    """組に現れた子を、応答を待たずに記録する（呼び出し元が途中で終わっても、次に照合できる）。"""
    known = {e["pid"] for e in _entries(record)}
    new = [{"pid": pid, "start": OS.process_start(pid)} for pid, _ in OS.group_members(record["pgid"]) or () if pid not in known]
    if new:
        record.setdefault("children", []).extend(new)
        _write_record(base, record)


def _wait_ready(base: Path | None, ws: Path, proc: subprocess.Popen, record: dict, old_token: str | None,
                deadline: float) -> tuple[dict, list[str]] | None:
    """起こした子が、この作業場所の画面として答えるまで待つ。起こし直すべきなら None。"""
    def ours(info: dict | None) -> bool:
        # 前の server.json が残っていると、/@fs/ はディスクの中身を返すので token が合ってしまう
        return bool(info) and info["token"] != old_token and OS.process_group(info["pid"]) in (proc.pid, None)

    while time.monotonic() < deadline:
        _note_children(base, record)
        if proc.poll() is not None:
            return None
        if ours(_read_server(ws)):
            found = _confirm(ws)
            if found and ours(found[0]):
                info, mine, other = found
                if mine and other:          # 片方の口に、ほかのサーバが居る
                    return None
                if mine:
                    return info, mine
        time.sleep(0.2)
    return None


def _abandon(base: Path | None, ws: Path, proc: subprocess.Popen, record: dict) -> bool:
    """起こし損ねた組を止める。止まったと確かめられなければ、記録を残す（後で --stop できる）。"""
    if OS.WINDOWS:
        if proc.poll() is None:         # 握っている間は、PID が使い回されない
            OS.kill_group(proc)
    else:
        # 記録する前に例外が出ると、SIGTERM で親が終わった後は孫を自分の組と照合できず、SIGKILL を送れない
        if proc.returncode is None:              # 回収した後は、組の番号が使い回されうる
            with contextlib.suppress(Exception):     # 補えなくても停止へ進む。書けないだけなら、手元の record には載る
                _note_children(base, record)
        if not _terminate(record, ws, proc):
            return False
    with contextlib.suppress(OSError):
        _record_file(base).unlink()
    return True


def start_server(base: Path | None, ws: Path, node: str, port: int) -> int:
    """dev を起こして、応答を確かめ、記録を残す。実際のポートを返す。"""
    log = PL.open_slide_root(base) / "server.log"
    deadline = time.monotonic() + START_TIMEOUT
    failed = Problem(f"サーバを起動できませんでした。ログを確認してください。（{log}）")
    if not _port_free(port):
        port = _free_port()
    log.write_bytes(b"")
    for _ in range(ATTEMPTS):
        if time.monotonic() >= deadline:
            break
        old = _read_server(ws)
        cmd = [node, str(ws / "node_modules" / "@open-slide" / "core" / "bin.js"), "dev", "--port", str(port), "--no-skills-check"]
        record = {"starting": time.time(), "port": port}
        _write_record(base, record)              # 起こした直後に終わっても、記録が残る
        with log.open("ab") as out:
            try:
                proc = subprocess.Popen(cmd, cwd=ws, env=_env(), stdin=subprocess.DEVNULL, stdout=out,
                                        stderr=subprocess.STDOUT, close_fds=True, **OS.group_kwargs())
            except OSError as e:
                _record_file(base).unlink(missing_ok=True)
                e.launch = True                  # 起こせなかった失敗。文は入口の describe が作る
                raise
        ready, stopped = False, True
        record.update(pid=proc.pid, pgid=proc.pid, start=None)
        try:
            _write_record(base, record)          # 開始時刻を調べる間に呼び出し元が終わっても、記録が残る
            record["start"] = OS.process_start(proc.pid)
            _write_record(base, record)
            found = _wait_ready(base, ws, proc, record, old["token"] if old else None, deadline)
            if found:
                info, hosts = found
                record.update(port=info["port"], token=info["token"], hosts=hosts)
                if info["pid"] not in {e["pid"] for e in _entries(record)}:
                    record.setdefault("children", []).append({"pid": info["pid"], "start": OS.process_start(info["pid"])})
                _write_record(base, record)
                ready = True
                return info["port"]
        finally:
            if not ready:                      # 失敗・中断: 自分が起こした組だけを止める
                with OS.hold_signals():        # 停止と記録の扱いの途中で、合図を例外にしない
                    stopped = _abandon(base, ws, proc, record)
        if not stopped:                        # 記録を次の起動で上書きしない
            break
        port = _free_port()
    raise failed


def _show(port: int, no_open: bool) -> None:
    """そのまま利用者に伝えられる 1 文。URL の後ろには何も付けない（起こしたときも、すでに動いていたときも同じ文）。"""
    url = f"http://localhost:{port}/"
    if no_open:
        say(f"画面の用意ができました。ブラウザで次の URL を開いてください: {url}")
        return
    try:
        opened = webbrowser.open(url)
    except (OSError, webbrowser.Error):
        opened = False
    if opened:
        say(f"ブラウザで画面を開きました。表示されないときは、次の URL を開いてください: {url}")
    else:
        say(f"ブラウザを開けませんでした。次の URL を開いてください: {url}")


def _by_hand(label: str) -> str:
    return (f"起動中のサーバ（{label}）を確認できません。`--stop` では止められません。"
            "そのプロセスを確認して終了してから、開き直してください。")


def open_server(port: int = DEFAULT_PORT, no_open: bool = False, base: Path | None = None) -> int:
    node = check_node()
    if workspace_status(base)[0] == "missing":
        _npm_tools()
    with _locked(base):
        ws = _ensure_locked(base).resolve()      # /@fs/ の許可と cwd は、実のパスでそろえる
        record = _read_record(base)
        found = identify_server(ws)
        left = _starting_left(record)
        if not found and left is not None and left > 0:
            say("前の起動の応答を待っています。")
            deadline = time.monotonic() + left
            while not found and time.monotonic() < deadline:
                time.sleep(0.2)
                found = identify_server(ws)
        if found:
            actual = found[0]["port"]
        else:
            label = _leftover(record, ws) if record else None
            if label is not None:             # 二重に起こさない
                if _record_state(record, ws) == "match":
                    raise Problem(RESTART_MESSAGE)
                raise Problem(_by_hand(label))
            actual = start_server(base, ws, node, port)
    _show(actual, no_open)
    return 0


# --- 止める ---------------------------------------------------------------------------------

def _wait(done, seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while not done():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.1)
    return True


def _served_pid(ws: Path) -> int | None:
    """この作業場所の token で答えるサーバの PID。開くときと違い、もう片方の口にほかのサーバが居ても「居る」とする。"""
    found = _confirm(ws)
    return found[0]["pid"] if found and found[1] else None


def _unrecorded(ws: Path) -> None:
    """この命令の記録で止められないサーバが動いていれば、止めずに PID を案内する。"""
    pid = _served_pid(ws)
    if pid is not None:
        raise Problem(f"記録に無いサーバ（PID {pid}）が動いています。止めていません。確認してから、そのプロセスを終了してください。")


def stop_server(base: Path | None = None) -> int:
    """記録した PID・開始時刻・組の番号がすべて一致するときだけ、その組を止める。"""
    if not PL.open_slide_root(base).is_dir():      # 一度も使っていない。何も作らない
        say(NOT_RUNNING)
        return 0
    # 記録は起こすときに書くので、記録が無くても、ほかの実行が導入・起動している途中かもしれない
    with _locked(base, "導入中か起動中です。終わってからもう一度 `--stop` を実行してください。"):
        ws = PL.open_slide_workspace(base).resolve()
        if not _record_file(base).is_file():
            _unrecorded(ws)
            say(NOT_RUNNING)
            return 0
        record = _read_record(base)
        left = _starting_left(record)
        if left is not None:
            state = "mismatch" if left > 0 else "dead"
        else:
            state = _record_state(record, ws) if record else ("mismatch" if _record_file(base).is_file() else "dead")
        if state == "dead":
            _record_file(base).unlink(missing_ok=True)
            _unrecorded(ws)
            say(NOT_RUNNING)
            return 0
        if state != "match":
            label = _leftover(record, ws) if record else None
            pid = None if label else _served_pid(ws)
            if pid is not None:
                label = f"PID {pid}"
            also = f"サーバ（{label}）が動いています。確認してから、そのプロセスを終了してください。" if label else ""
            raise Problem(f"自分が起動したサーバを確認できないため停止しません。{also}記録を確認してください。（{_record_file(base)}）")
        gone = _terminate(record, ws)
        hosts = [h for h in record.get("hosts") or () if h in HOSTS]
        port = record.get("port")
        closed = lambda: type(port) is not int or not any(_accepts(h, port) for h in hosts)   # noqa: E731
        if not (gone and _wait(closed, STOP_TIMEOUT)):
            raise Problem(f"停止を確認できません。記録とログを確認してください。（{PL.open_slide_root(base)}）")
        _record_file(base).unlink(missing_ok=True)
    say("停止しました。")
    return 0


# --- 入口 -----------------------------------------------------------------------------------

def _port(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        value = 0
    if not 0 < value < 65536:
        raise argparse.ArgumentTypeError("ポートは 1〜65535 の整数です")
    return value


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="slide.py open-slide",
                                 description="open-slide の画面を開く（作業場所が無ければ作る）")
    ap.add_argument("--port", type=_port, help=f"起こすときのポート（既定 {DEFAULT_PORT}。使われていれば別の空きポート）")
    ap.add_argument("--no-open", action="store_true", help="ブラウザを開かず、URL だけ出す")
    ap.add_argument("--stop", action="store_true", help="この命令が起こしたサーバを止める")
    return ap


def main(argv: list[str]) -> int:
    ap = parser()
    a = ap.parse_args(argv)
    if a.stop and (a.port is not None or a.no_open):
        ap.error("--stop は --port・--no-open と一緒に使えません")
    restore = OS.exit_on_stop()      # 止められても、起こした子の組を止めて終わる
    try:
        if a.stop:
            return stop_server()
        return open_server(a.port or DEFAULT_PORT, a.no_open)
    except Problem as e:
        print(f"NG: {e}", file=sys.stderr)
        return e.rc
    except OSError as e:
        print(f"NG: {describe(e, '画面の操作に失敗した')}", file=sys.stderr)
        return 1
    finally:
        restore()
