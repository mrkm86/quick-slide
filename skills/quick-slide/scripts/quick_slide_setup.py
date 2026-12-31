#!/usr/bin/env python3
"""Quick Slide の導入の確かめ（`--doctor`）と、管理者の権限なしで入れられるものを入れる（`--setup`）。

    python3 quick_slide_setup.py --doctor            # 何が揃っていて何が足りないか（何も書かない）
    python3 quick_slide_setup.py --setup             # 入れる前に、何をどこへ入れるかを出して聞く
    python3 quick_slide_setup.py --setup --yes       # 聞かずに入れる（会話で利用者に聞いてから使う）
    python3 quick_slide_setup.py --setup --open-slide   # open-slide の作業場所だけを作る（聞かない。始める前に 1 行言う）

見るもの: Python と 4 つのパッケージ（python-pptx・lxml・Pillow・PyYAML）・Node・puppeteer-core・Chrome（headless shell）・
`codex` CLI と ChatGPT のログイン（絵を描くときだけ）・道具の置き場。Quick Slide の置き場の puppeteer-core は、
Node で読み込めるかまで確かめる（欠けていれば入れ直す）。

入れるもの（`--setup`。どれも Quick Slide の置き場か利用者の場所。全体に入れるもの・ログインはしない。コマンドを言う）:

| 何 | どこへ | どうやって |
|---|---|---|
| Python のパッケージ | 利用者の場所（`pip --user`） | `python3 -m pip install --user …`（Python が「外から管理されている」ときは入れずに手順を言う） |
| puppeteer-core | `<置き場>/engines/html-slide/node/` | `npm install --prefix … puppeteer-core` |
| Chrome（headless shell） | `<置き場>/engines/html-slide/chrome/` | `@puppeteer/browsers install chrome-headless-shell@stable --path …` |

Node・`codex` CLI は入れない（入れ方を言う）。`codex login` もしない（コマンドを言う）。

puppeteer-core と Chrome は、置き場の隣の一時フォルダ（`installing-*`）に入れてから移す。止めたときに消すのは、その一時フォルダだけ。
中身のある置き場は上書きも削除もしない。Chrome は版のフォルダだけを足す。puppeteer-core は、入れ終えてから前の置き場を
丸ごと隣の `node.before-*` へ移して、新しい置き場を置く。置き場がリンクで中身があるときは、何も変えずに失敗する。

`node`・`npm`・`codex` は、PATH で見つからなければよくある置き場（npm のグローバルの置き場など）も探す
（芯の `clidirs.py`）。**Codex の中で走らせたとき**（`CODEX_SANDBOX`・`CODEX_THREAD_ID` などの印がある）は、入っているものが
見えないことがあるので、それらが見つからなくても入れる案内はせず、利用者のターミナルで `--doctor` を走らせて確かめてもらう
（JSON の `inside_codex`）。

出力: 日本語の行のあと、**stdout の最終行は JSON 1 行**。終了コードは 0=図解が作れる（入れ終えた）/ 2=入力の誤り /
4=足りないものがある（入れられなかった）。`--setup --open-slide` だけは、導入の失敗が 1。標準ライブラリだけを使う。
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import platform
import runpy
import secrets
import shlex
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path
from typing import Any, Callable

EXIT_OK = 0
EXIT_INPUT = 2
EXIT_FAILED = 4

ENV_HOME = "QUICK_SLIDE_HOME"
PYTHON_MIN = (3, 12)   # 試験で確かめている一番古い版
NODE_MIN = 18
PACKAGES = (("python-pptx", "pptx"), ("lxml", "lxml"), ("Pillow", "PIL"), ("PyYAML", "yaml"))
CHROME_SPEC = "chrome-headless-shell@stable"

SKILLS_DIR = Path(__file__).resolve().parents[2]
# CLI の探し方（芯と同じ中身）。import せずに読む（配ったプラグインの中に __pycache__ を書かない）
CLI = runpy.run_path(str(Path(__file__).resolve().parents[3] / "core" / "slidecore" / "clidirs.py"), run_name="clidirs")
BROWSER_PY = SKILLS_DIR.parent / "core" / "slidecore" / "browser.py"
# 入れるときに打つコマンド。この診断を動かしている Python そのもので書く（Windows の python3 は Store のスタブで、
# python と py -3 で版も site-packages も違うことがある。A1）
SETUP_CMD = (subprocess.list2cmdline if os.name == "nt" else shlex.join)(
    [sys.executable, str(Path(__file__).resolve()), "--setup"])
DOCTOR_CMD = (subprocess.list2cmdline if os.name == "nt" else shlex.join)(
    [sys.executable, str(Path(__file__).resolve()), "--doctor"])
# Codex が会話の中でコマンドを走らせるときに付く印。どれかがあれば「Codex の中」とみなす（Windows はサンドボックスの印が
# 付かないことがあるので、会話の印も見る）
CODEX_MARKERS = ("CODEX_SANDBOX", "CODEX_SANDBOX_NETWORK_DISABLED", "CODEX_THREAD_ID", "CODEX_SESSION_ID")
# 入れるコマンドに渡す環境。子の Python（pip）も UTF-8 で出させる（この出力に混ざるので）
INSTALL_ENV = {**CLI["with_search_path"](os.environ), "PYTHONUTF8": "1"}


def data_root(explicit: str | None) -> Path:
    """芯の `places.py` と同じ既定（`$QUICK_SLIDE_HOME` → `~/.quick-slide`）。"""
    for value in (explicit, os.environ.get(ENV_HOME)):
        if value:
            return Path(value).expanduser().resolve()
    return (Path.home() / ".quick-slide").resolve()


def inside_codex() -> bool:
    return any(os.environ.get(name) for name in CODEX_MARKERS)


def which(command: str) -> str | None:
    """PATH と、よくある置き場から探す（芯と同じ探し方）。"""
    return CLI["which"](command)


def maybe_hidden(fix: str) -> str:
    """見つからないときの直し方。Codex の中では、入れる前にターミナルで確かめてもらう（見えないだけのことがある）。"""
    if not inside_codex():
        return fix
    return (f"Codex の中からは、入っているものが見えないことがあります。すぐに入れずに、利用者のターミナルで `{DOCTOR_CMD}` を"
            f"走らせて確かめてください（そこでも見つからなければ: {fix}）")


def say(line: str = "") -> None:
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def emit(obj: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False, sort_keys=True) + "\n")
    sys.stdout.flush()


def run(cmd: list[str], *, env: dict[str, str] | None = None, timeout: float = 20.0) -> tuple[int | None, str]:
    """短いコマンドを走らせ、(終了コード, 標準出力＋標準エラー) を返す。起動できなければ (None, "")。"""
    # 子の Python も UTF-8 で出させる（Windows の既定は cp932）。ほかの道具の出力が UTF-8 でなくても落ちない
    # PATH にはよくある置き場も足す（npm の包みの codex は node を PATH で探す）
    env = {**CLI["with_search_path"](os.environ if env is None else env), "PYTHONUTF8": "1"}
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env, stdin=subprocess.DEVNULL,
                           encoding="utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError):
        return None, ""
    return r.returncode, (r.stdout or "") + (r.stderr or "")


class Report:
    """確かめた結果。level: ok / warn（無くても動く・一部だけ使えない）/ ng（要る）。"""

    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []

    def add(self, key: str, label: str, level: str, detail: str, *, fix: str | None = None,
            needed_for: tuple[str, ...] = (), **extra: Any) -> dict[str, Any]:
        item = {"id": key, "label": label, "level": level, "ok": level != "ng", "detail": detail, "fix": fix,
                "needed_for": list(needed_for), **extra}
        self.items.append(item)
        return item

    def get(self, key: str) -> dict[str, Any]:
        return next(i for i in self.items if i["id"] == key)

    def lacking(self, *uses: str) -> list[dict[str, Any]]:
        """その使い方に要るのに足りない物。"""
        return [i for i in self.items if i["level"] == "ng" and {*uses, "all"} & set(i["needed_for"])]

    def ready(self) -> dict[str, bool]:
        return {"pages": not self.lacking("pages"), "images": not self.lacking("pages", "images")}


# --- 確かめる ------------------------------------------------------------------

def externally_managed() -> bool:
    """この Python が「外から管理されている」（PEP 668。pip --user が断られる）か。仮想環境なら違う。"""
    if sys.prefix != getattr(sys, "base_prefix", sys.prefix):
        return False
    stdlib = sysconfig.get_paths().get("stdlib")
    return bool(stdlib) and (Path(stdlib) / "EXTERNALLY-MANAGED").is_file()


def check_python(rep: Report) -> list[str]:
    v = sys.version_info
    ok = (v.major, v.minor) >= PYTHON_MIN
    rep.add("python", "Python", "ok" if ok else "ng", f"{v.major}.{v.minor}.{v.micro}（{sys.executable}）",
            fix=None if ok else (f"Python {PYTHON_MIN[0]}.{PYTHON_MIN[1]} 以上で走らせてください（Windows は `py -3`。"
                                 "入っていなければ python.org か Homebrew で入れる）"),
            needed_for=("all",))
    import importlib.util
    try:
        from importlib import metadata
    except ImportError:  # pragma: no cover
        metadata = None  # type: ignore[assignment]
    missing = []
    for dist, mod in PACKAGES:
        found = importlib.util.find_spec(mod) is not None
        version = None
        if found and metadata is not None:
            try:
                version = metadata.version(dist)
            except Exception:  # noqa: BLE001 - 版が読めなくても入っている
                version = None
        if not found:
            missing.append(dist)
        rep.add(f"package:{dist}", dist, "ok" if found else "ng", version or ("入っています" if found else "入っていません"),
                fix=None if found else f"{SETUP_CMD}（pip --user で入れます）", needed_for=("all",))
    return missing


def check_node(rep: Report) -> dict[str, Any]:
    node = which("node")
    if not node:
        rep.add("node", "Node", "ng", "見つかりません",
                fix=maybe_hidden(f"Node {NODE_MIN} 以上を入れてください（nodejs.org のインストーラか `brew install node`。管理者の権限が要ることがあるので、Quick Slide は入れません）"),
                needed_for=("pages",))
        rep.add("npm", "npm", "ng", "見つかりません（Node と一緒に入ります）", needed_for=())
        return {"node": None, "npm": None}
    rc, out = run([node, "--version"])
    version = out.strip() if rc == 0 else "?"
    try:
        major = int(version.lstrip("v").split(".")[0])
    except ValueError:
        major = 0
    ok = major >= NODE_MIN
    rep.add("node", "Node", "ok" if ok else "ng", f"{version}（{node}）",
            fix=None if ok else f"Node {NODE_MIN} 以上に上げてください", needed_for=("pages",))
    npm = which("npm")
    rep.add("npm", "npm", "ok" if npm else "warn", npm or "見つかりません（puppeteer-core と Chrome を入れるのに使います）")
    return {"node": node, "npm": npm}


def browser_report(home: Path) -> dict[str, Any] | None:
    """芯の `browser.py`（在りかの探し方の正本）に聞く。"""
    env = dict(os.environ, **{ENV_HOME: str(home), "PYTHONDONTWRITEBYTECODE": "1"})
    rc, out = run([sys.executable, str(BROWSER_PY)], env=env)
    if rc != 0:
        return None
    try:
        return json.loads(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None


LOAD_TIMEOUT = 60.0
UNLOADABLE = 41                 # 下の子が「読み込めない」と言う終了コード（ほかの失敗と分ける）
# 描く側（core/web の .mjs）と同じ形で読み込む
LOAD_JS = ("try { require(require('path').join(process.env.HTML_SLIDE_NODE_MODULES, 'puppeteer-core')) } "
           f"catch (e) {{ process.exit({UNLOADABLE}) }}")


def unloadable(node: str, node_modules: str) -> bool:
    """puppeteer-core を Node で読み込めないと分かったときだけ True（時間切れ・起こせないときは False）。"""
    open_slide_module()                 # 芯を import の道に足す
    from slidecore import oscompat
    restore = oscompat.exit_on_stop()   # 止められても、起こした子を残さない
    try:
        r = oscompat.run_group([node, "-e", LOAD_JS], timeout=LOAD_TIMEOUT, capture_output=True,
                               env=dict(os.environ, HTML_SLIDE_NODE_MODULES=node_modules))
    except (OSError, subprocess.TimeoutExpired, oscompat.StopFailed):
        return False
    finally:
        restore()
    return r.returncode == UNLOADABLE


def check_browser(rep: Report, home: Path, node: str | None = None) -> dict[str, Any] | None:
    """node は、版まで確かめた Node（無ければ None。そのときは読み込みを確かめない）。"""
    found = browser_report(home)
    if found is None:
        rep.add("puppeteer-core", "puppeteer-core", "ng", "探せませんでした（core/slidecore/browser.py が動きません）",
                needed_for=("pages",))
        rep.add("chrome", "Chrome（headless shell）", "ng", "探せませんでした", needed_for=("pages",))
        return None
    where = {"env": "環境変数", "config": "エンジンの設定", "quick-slide": "Quick Slide の置き場", "legacy": "前からの置き場"}
    nm = found["node_modules"]
    lacking = "入っていません"
    if nm["ok"] and nm["source"] == "quick-slide" and node and unloadable(node, nm["path"]):
        nm["ok"] = False                # 入れる手順（plan_steps）もこれを見る
        lacking = "中身が欠けていて読み込めません"
    rep.add("puppeteer-core", "puppeteer-core", "ok" if nm["ok"] else "ng",
            f"{nm['path']}（{where.get(nm['source'], nm['source'])}）" if nm["ok"] else f"{lacking}（入れる先: {nm['path']}）",
            fix=None if nm["ok"] else f"{SETUP_CMD}", needed_for=("pages",), source=nm["source"])
    ch = found["chrome"]
    rep.add("chrome", "Chrome（headless shell）", "ok" if ch["ok"] else "ng",
            f"{ch['path']}（{where.get(ch['source'], ch['source'])}）" if ch["ok"] else f"入っていません（入れる先: {ch['where']}）",
            fix=None if ch["ok"] else f"{SETUP_CMD}", needed_for=("pages",), source=ch["source"])
    return found


def codex_cli() -> str | None:
    value = os.environ.get("IMAGE_SLIDE_CODEX")
    if value:
        return value if Path(value).is_file() else which(value)
    return which("codex")


def check_codex(rep: Report) -> None:
    codex = codex_cli()
    if not codex:
        rep.add("codex", "codex CLI（絵を描く）", "ng", "見つかりません",
                fix=maybe_hidden("`npm install -g @openai/codex` で入れてください（全体に入れるので Quick Slide は入れません）"),
                needed_for=("images",))
        rep.add("codex_login", "ChatGPT のログイン（codex）", "ng", "codex が無いので確かめられません",
                fix=maybe_hidden("codex を入れたあと `codex login`（ChatGPT でログイン）"), needed_for=("images",))
        return
    rep.add("codex", "codex CLI（絵を描く）", "ok", codex, needed_for=("images",))
    rc, out = run([codex, "login", "status"])
    said = out.lower()
    # 出力そのものは出さない（API キーの一部が載ることがある）。分かったことだけ言う
    if rc == 0 and "chatgpt" in said:
        rep.add("codex_login", "ChatGPT のログイン（codex）", "ok", "ChatGPT でログインしています", needed_for=("images",))
    elif rc == 0 and "api key" in said:
        rep.add("codex_login", "ChatGPT のログイン（codex）", "ng", "API キーでログインしています（Quick Slide は ChatGPT のサブスク枠で描きます）",
                fix="ターミナルで `codex logout` のあと `codex login`（ChatGPT でログイン）", needed_for=("images",))
    else:
        rep.add("codex_login", "ChatGPT のログイン（codex）", "ng", "ログインしていません（または確かめられません）",
                fix="ターミナルで `codex login`（ChatGPT でログイン）。Quick Slide はログインを代わりにしません",
                needed_for=("images",))


def check_home(rep: Report, home: Path) -> dict[str, Any]:
    exists = home.is_dir()
    parent = home if exists else next((p for p in home.parents if p.exists()), Path("/"))
    writable = os.access(parent, os.W_OK)
    free = None
    try:
        free = shutil.disk_usage(parent).free
    except OSError:
        pass
    detail = f"{home}（{'あります' if exists else 'まだありません。入れるときに作ります'}）"
    if free is not None:
        detail += f"・空き {free / 1e9:.1f} GB"
    rep.add("home", "道具の置き場", "ok" if writable else "ng", detail,
            fix=None if writable else f"{parent} に書き込めません。環境変数 {ENV_HOME} で書ける場所を指してください",
            needed_for=("all",))
    return {"exists": exists, "writable": writable, "free_bytes": free}



# Windows で置き場を読めてはいけない広いグループ（名前は訳されるので SID で比べる。ADR 0012）
WIDE_READERS = {"S-1-1-0": "Everyone", "S-1-5-32-545": "Users", "S-1-5-11": "Authenticated Users"}


def windows_wide_readers(path: Path) -> list[str] | None:
    """置き場（無ければ、在る一番近い親）を読める広いグループの名前。調べられなければ None。

    DACL の「許す」の ACE のうち、読める権利（FILE_READ_DATA・GENERIC_READ・GENERIC_ALL）を持ち、継承用だけでないもの。
    """
    import ctypes
    from ctypes import wintypes

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi.GetNamedSecurityInfoW.argtypes = (wintypes.LPCWSTR, ctypes.c_int, wintypes.DWORD,
                                             ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_void_p),
                                             ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_void_p),
                                             ctypes.POINTER(ctypes.c_void_p))
    advapi.GetAce.argtypes = (ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p))
    advapi.ConvertSidToStringSidW.argtypes = (ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR))
    kernel.LocalFree.argtypes = (ctypes.c_void_p,)

    class Acl(ctypes.Structure):
        _fields_ = [("AclRevision", ctypes.c_ubyte), ("Sbz1", ctypes.c_ubyte), ("AclSize", ctypes.c_ushort),
                    ("AceCount", ctypes.c_ushort), ("Sbz2", ctypes.c_ushort)]

    target = path if path.exists() else next((q for q in path.parents if q.exists()), None)
    if target is None:
        return None
    dacl, sd = ctypes.c_void_p(), ctypes.c_void_p()
    if advapi.GetNamedSecurityInfoW(str(target), 1, 4, None, None, ctypes.byref(dacl), None, ctypes.byref(sd)) != 0:
        return None   # SE_FILE_OBJECT・DACL_SECURITY_INFORMATION
    try:
        if not dacl.value:
            return ["Everyone"]   # DACL が無い＝誰でも読める
        found: list[str] = []
        for i in range(ctypes.cast(dacl, ctypes.POINTER(Acl)).contents.AceCount):
            ace = ctypes.c_void_p()
            if not advapi.GetAce(dacl, i, ctypes.byref(ace)):
                continue
            ace_type, ace_flags = ctypes.cast(ace, ctypes.POINTER(ctypes.c_ubyte * 2)).contents
            if ace_type != 0 or ace_flags & 0x08:   # ACCESS_ALLOWED_ACE_TYPE だけ・INHERIT_ONLY_ACE は除く
                continue
            mask = ctypes.cast(ace.value + 4, ctypes.POINTER(wintypes.DWORD)).contents.value
            if not mask & (0x0001 | 0x80000000 | 0x10000000):
                continue
            text = wintypes.LPWSTR()
            if advapi.ConvertSidToStringSidW(ctypes.c_void_p(ace.value + 8), ctypes.byref(text)):
                sid = text.value
                kernel.LocalFree(ctypes.cast(text, ctypes.c_void_p))
                if sid in WIDE_READERS and WIDE_READERS[sid] not in found:
                    found.append(WIDE_READERS[sid])
        return found
    finally:
        kernel.LocalFree(sd)


def windows_long_paths_enabled() -> bool | None:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\FileSystem") as key:
            return bool(winreg.QueryValueEx(key, "LongPathsEnabled")[0])
    except OSError:
        return None


# 置き場の下に作る一番深いパスの長さの見積もり（入れた Chrome と Node の部品の中）
DEEPEST_UNDER_HOME = 180


def check_home_windows(rep: Report, home: Path) -> None:
    """Windows で置き場を守れているか（ADR 0012）。どれも「注意」で、作るのは止めない。"""
    readers = windows_wide_readers(home)
    if readers is None:
        rep.add("home_access", "置き場のアクセス権", "warn", "調べられませんでした")
    elif readers:
        rep.add("home_access", "置き場のアクセス権", "warn",
                f"{'・'.join(readers)} が読めます（中のファイルを、このパソコンのほかの利用者が読めます）",
                fix=f"置き場をあなたのユーザーのフォルダ（{Path.home()}）の下に置くか、環境変数 {ENV_HOME} で指し直してください")
    else:
        rep.add("home_access", "置き場のアクセス権", "ok", "あなたと管理者だけが読めます")
    clouds = [Path(v) for v in (os.environ.get(n) for n in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial")) if v]
    synced = next((c for c in clouds if home == c or c in home.parents), None)
    if synced is not None:
        rep.add("home_cloud", "置き場のクラウド同期", "warn",
                f"OneDrive の同期先（{synced}）の中にあります。中のファイルがクラウドへ送られます",
                fix=f"環境変数 {ENV_HOME} で、同期しないフォルダ（例: {Path.home() / '.quick-slide'}）を指してください")
    long_paths = windows_long_paths_enabled()
    if long_paths is False and len(str(home)) + DEEPEST_UNDER_HOME > 260:
        rep.add("long_paths", "長いパス", "warn",
                f"置き場のパスが長く（{len(str(home))} 文字）、Windows の長いパス（260 文字を超えるもの）が有効でありません",
                fix=f"環境変数 {ENV_HOME} で短いパスを指すか、Windows の「長いパスを有効にする」（LongPathsEnabled）を有効にしてください")


def open_slide_module():
    """芯の open-slide の部品（標準ライブラリだけ）。__pycache__ は残さない。"""
    sys.dont_write_bytecode = True
    core = str(SKILLS_DIR.parent / "core")
    if core not in sys.path:
        sys.path.insert(0, core)
    from slidecore import open_slide_workspace
    return open_slide_workspace


def check_open_slide(rep: Report, home: Path) -> None:
    """open-slide の作業場所（`--doctor` だけ。何も書かず、ready にも数えない）。"""
    status, detail = open_slide_module().workspace_status(home)
    level, text, fix = {
        "ok": ("ok", f"ok（{detail}）", None),
        "ng": ("ng", f"ng（足りないもの: {detail}）", "作業場所の中身を確認してください（Quick Slide は消しも直しもしません）"),
        "missing": ("warn", "未作成", f"画面を開くときに作ります。先に入れるなら {SETUP_CMD} --open-slide"),
    }[status]
    rep.add("open_slide", "open-slide の作業場所", level, text, fix=fix)


def setup_open_slide(home: Path) -> int:
    """open-slide の作業場所だけを作る。"""
    mod = open_slide_module()
    from slidecore import oscompat      # open_slide_module が芯を import の道に足している
    restore = oscompat.exit_on_stop()   # 止められても、起こした npm の組を止めて終わる（open_slide_workspace.main と同じ）
    try:
        status = mod.workspace_status(home)[0]
        ws = mod.ensure_workspace(home)
        message, rc = (f"open-slide の作業場所は導入済みです: {ws}" if status == "ok" else f"導入しました: {ws}"), EXIT_OK
    except mod.Problem as exc:
        ws, message, rc = None, str(exc), exc.rc
    except OSError as exc:
        from slidecore.oserrors import describe   # open_slide_module が芯を import の道に足している
        ws, message, rc = None, describe(exc, "導入できませんでした"), 1
    finally:
        restore()
    say(message)
    emit({"status": "setup", "ok": rc == EXIT_OK, "open_slide": str(ws) if ws else None, "home": str(home), "message": message})
    return rc


def doctor(home: Path) -> tuple[Report, dict[str, Any]]:
    rep = Report()
    facts: dict[str, Any] = {}
    facts["missing_packages"] = check_python(rep)
    facts.update(check_node(rep))
    facts["browser"] = check_browser(rep, home, facts["node"] if rep.get("node")["level"] == "ok" else None)
    check_codex(rep)
    facts["home"] = check_home(rep, home)
    if os.name == "nt":
        check_home_windows(rep, home)
    return rep, facts


MARK = {"ok": "OK", "warn": "注意", "ng": "足りない"}


def usable(rep: Report, *uses: str) -> str:
    """「（使える）」か、足りない物の名前を添えた「（まだ: …）」。"""
    lack = rep.lacking(*uses)
    if not lack:
        return "（使える）"
    ids = {i["id"] for i in lack}
    unknown = {"codex", "codex_login"} <= ids      # codex が無ければ、ログインは確かめられていない
    names = [i["label"] for i in lack if not (unknown and i["id"] == "codex_login")]
    return f"（まだ: {'・'.join(names)}が必要{'。ChatGPT のログインは未確認' if unknown else ''}）"


def print_report(rep: Report, home: Path) -> None:
    say(f"Quick Slide の導入の確かめ（道具の置き場: {home}・{platform.system()} {platform.machine()}）")
    if inside_codex():
        say("  ※ Codex の中で確かめています。Node・codex が「足りない」と出ても、入っているのに見えないだけのことがあります")
    for i in rep.items:
        say(f"  [{MARK[i['level']]}] {i['label']}: {i['detail']}")
        if i["fix"] and i["level"] != "ok":
            say(f"         → {i['fix']}")
    say(f"使えるもの: 図解・動きのページ{usable(rep, 'pages')}・絵のページ{usable(rep, 'pages', 'images')}")
    if inside_codex():
        say("  ※ これは Codex の中から見えたものだけでの判断です")


# --- 入れる --------------------------------------------------------------------

def plan_steps(rep: Report, facts: dict[str, Any], home: Path) -> tuple[list[dict[str, Any]], list[str]]:
    """入れる手順（コマンドつき）と、Quick Slide が入れないもの（人がすること）。"""
    steps: list[dict[str, Any]] = []
    manual: list[str] = []
    engine = home / "engines" / "html-slide"
    missing = facts.get("missing_packages") or []
    if missing:
        if externally_managed():
            manual.append(f"Python のパッケージ（{'・'.join(missing)}）: この Python（{sys.executable}）は外から管理されているので、"
                          "pip --user では入れません。Homebrew の Python なら `brew install python-lxml pillow` などで入れるか、"
                          f"`{sys.executable} -m pip install --user --break-system-packages {' '.join(missing)}` を自分で判断して実行してください")
        else:
            steps.append({"id": "packages", "what": f"Python のパッケージ（{'・'.join(missing)}）を利用者の場所に入れる（pip --user）",
                          "cmd": [sys.executable, "-m", "pip", "install", "--user", *missing]})
    found = facts.get("browser") or {}
    npm = facts.get("npm")
    node_bin = facts.get("node")
    nm = (found.get("node_modules") or {}) if found else {}
    ch = (found.get("chrome") or {}) if found else {}
    if not node_bin:
        manual.append("Node: " + maybe_hidden("nodejs.org のインストーラか `brew install node` で入れてください（そのあと、もう一度 --setup）"))
    target_nm = engine / "node" / "node_modules"
    if node_bin and nm and not nm.get("ok"):
        if nm.get("source") in ("env", "config"):
            manual.append(f"puppeteer-core: {'環境変数' if nm['source'] == 'env' else 'エンジンの設定'}が {nm['path']} を指しています。"
                          "そこに入れるか、指定を外してください")
        elif not npm:
            manual.append("puppeteer-core: npm が無いので入れられません（Node と一緒に入ります）")
        else:
            steps.append({"id": "puppeteer-core", "what": f"puppeteer-core を {engine / 'node'} に入れる（npm・全体には入れない）",
                          "cmd": [npm, "install", "--prefix", str(engine / "node"), "--no-audit", "--no-fund", "puppeteer-core"]})
    if node_bin and ch and not ch.get("ok"):
        if ch.get("source") in ("env", "config"):
            manual.append(f"Chrome: {'環境変数' if ch['source'] == 'env' else 'エンジンの設定'}が {ch['where']} を指しています。"
                          "そこに入れるか、指定を外してください")
        else:
            steps.append({"id": "chrome", "what": f"Chrome（headless shell）を {engine / 'chrome'} に入れる（@puppeteer/browsers・全体には入れない）",
                          "cmd": None, "path": str(engine / "chrome"), "node_modules": str(target_nm)})
    for key in ("codex", "codex_login"):
        item = rep.get(key)
        if item["level"] != "ok" and item["fix"]:
            manual.append(f"{item['label']}: {item['fix']}")
    return steps, manual


def browsers_command(step: dict[str, Any], npm: str | None, node_bin: str | None) -> list[str] | None:
    """Chrome を入れるコマンド。puppeteer-core と一緒に入る @puppeteer/browsers を使う（無ければ npx で取る）。"""
    nm = Path(step["node_modules"])
    # Windows の npm は .bin に bash 用の browsers と browsers.cmd を両方置く。bash 用は Windows では起こせない
    names = ("browsers.cmd", "browsers") if os.name == "nt" else ("browsers", "browsers.cmd")
    for exe in (nm / ".bin" / n for n in names):
        if exe.is_file():
            return [str(exe), "install", CHROME_SPEC, "--path", step["path"]]
    npx = which("npx") or (str(Path(npm).with_name("npx")) if npm else None)
    if npx and Path(npx).exists():
        return [npx, "--yes", "@puppeteer/browsers", "install", CHROME_SPEC, "--path", step["path"]]
    return None


def ask(question: str) -> bool:
    if not sys.stdin.isatty():
        return False
    try:
        return input(question + " [y/N] ").strip().lower() in ("y", "yes", "はい")
    except EOFError:
        return False


def quietly(line: str) -> None:
    with contextlib.suppress(OSError, ValueError):     # 書けなくても、後始末と元の例外を止めない
        say(line)


def is_link(path: Path) -> bool:
    return path.is_symlink() or getattr(os.path, "isjunction", lambda _: False)(path)


def has_content(path: Path) -> bool:
    """最終の場所に、丸ごと置き換えてはいけない物がある（中身のあるフォルダ・リンク・junction・ファイル）。"""
    if not os.path.lexists(path):
        return False
    return is_link(path) or not path.is_dir() or any(path.iterdir())


def run_child(cmd: list[str], state: dict[str, bool]) -> int | None:
    """入れるコマンドを 1 つ流して終了コードを返す。起こせない・時間切れは None。

    state["stopped"] は「起こした子は残っていない」。起こしてから確かめられるまでは False。
    """
    from slidecore import oscompat
    say(f"  $ {' '.join(cmd)}")
    proc, done = None, False
    try:
        try:
            with oscompat.hold_signals():         # 起こしてから控えるまでに止められると、子が残る
                proc = oscompat.popen_group(cmd, stdin=subprocess.DEVNULL, env=INSTALL_ENV)
                state["stopped"] = False
            proc.wait(timeout=1800)
            done = True
        finally:
            if proc is not None:
                state["stopped"], _ = oscompat.stop_reported(proc, done=done)
    except (OSError, subprocess.SubprocessError) as exc:
        say(f"  動きませんでした（{exc.__class__.__name__}）")
        return None
    return proc.returncode


def move_whole(made: Path, final: Path) -> bool:
    """final が無いか本物の空フォルダのときだけ、made を丸ごと置く。中身があれば何も変えずに False。"""
    from slidecore import oscompat
    if has_content(final):
        return False
    try:
        if final.is_dir():
            final.rmdir()                       # 空でなければ失敗する
        oscompat.rename_new(made, final)
    except oscompat.RenameUnsupported:
        raise
    except OSError:
        if has_content(final):                  # 確かめた後に、中身ができた
            return False
        raise
    return True


def move_chrome_versions(made: Path, final: Path) -> bool:
    """中身のある Chrome のフォルダには、今回の版のフォルダだけを足す。同じ名前があれば、上書きも削除もしない。"""
    from slidecore import oscompat
    source = made / "chrome-headless-shell"
    versions = [p for p in source.iterdir() if p.is_dir() and not p.name.startswith(".")] if source.is_dir() else []
    if not versions:
        say("  入れた Chrome の版のフォルダが見つかりませんでした。")
        return False
    target = final / "chrome-headless-shell"
    target.mkdir(parents=True, exist_ok=True)
    for version in versions:
        try:
            oscompat.rename_new(version, target / version.name)
        except FileExistsError:
            say(f"  同じ名前のフォルダがあるので置きませんでした: {target / version.name}"
                "（中身を確かめて、要らなければ消してから、もう一度 --setup）")
            return False
    return True


def swap_folder(made: Path, final: Path) -> bool:
    """中身のある置き場 final を隣の未使用の名前へ丸ごと移し、made を final に置く。置けなければ元に戻す。

    前からある物は消さず、混ぜない。呼ぶ側が合図を保留する（2 回の付け替えの間で切らない）。
    """
    from slidecore import oscompat
    if is_link(final) or not final.is_dir():
        quietly(f"  {final} がフォルダでなくなったので、何も変えませんでした。場所を確かめて、もう一度 --setup を流してください。")
        return False
    aside = final.with_name(f"{final.name}.before-{secrets.token_hex(4)}")
    try:
        oscompat.rename_new(final, aside)
    except oscompat.RenameUnsupported:
        raise
    except OSError as exc:
        quietly(f"  前の置き場を移せなかったので、何も変えませんでした（{exc.__class__.__name__}）: {final}"
                "（使っているプログラムを閉じて、もう一度 --setup）")
        return False
    try:
        oscompat.rename_new(made, final)
    except OSError as exc:
        try:
            oscompat.rename_new(aside, final)
        except OSError:
            quietly(f"  新しい物を置けず、元にも戻せませんでした（{exc.__class__.__name__}）。前の置き場はここにあります: {aside}")
        else:
            quietly(f"  新しい物を置けなかったので、前の置き場に戻しました（{exc.__class__.__name__}）: {final}")
        return False
    quietly(f"  前の置き場は消さずに移しました（要らなければ消してください）: {aside}")
    return True


def remove_own(folder: Path, identity: tuple[int, int]) -> None:
    """この実行が作った一時のフォルダを消す。作ったときと同じ本物のフォルダのときだけ。"""
    with contextlib.suppress(OSError):
        now = os.lstat(folder)
        if (now.st_dev, now.st_ino) == identity and not is_link(folder):
            shutil.rmtree(folder, ignore_errors=True)
    if os.path.lexists(folder):
        quietly(f"  一時のフォルダが残りました: {folder}")


def run_install(step_id: str, command: Callable[[Path], list[str]], final: Path) -> bool:
    """puppeteer-core か Chrome を入れる。入れられたら True。

    final と同じ親に専用の一時フォルダを作って入れ、できた物を final へ移す。止められたり失敗したりしたときに消すのは、
    その一時のフォルダだけで、final には触れない。中身のある puppeteer-core の置き場は、入れ終えてから丸ごと入れ替える。
    """
    from slidecore import oscompat
    state = {"stopped": True}
    occupied = False
    if step_id == "puppeteer-core":
        if os.path.lexists(final) and not is_link(final) and not final.is_dir():
            final.mkdir()                           # フォルダでなければ、ここで失敗する（ファイルは移さない）
        occupied = has_content(final)
        if is_link(final):
            if final.is_dir() and any(final.iterdir()):
                say(f"  {final} はリンクで、先に中身があるので、何も変えませんでした。リンクと先の中身を確かめて、"
                    "リンクを外すか先を空にしてから、もう一度 --setup を流してください。")
                return False
            final, occupied = final.resolve(), False          # 先が空（か無い）なら、実体の側に置く
    parent = final.resolve().parent                 # 実体の隣に作る（移すときにボリュームをまたがない）
    parent.mkdir(parents=True, exist_ok=True)
    staging, identity = None, (0, 0)
    try:
        with oscompat.hold_signals():               # 作ってから控えるまでに止められると、残る
            staging = Path(tempfile.mkdtemp(prefix="installing-", dir=parent))
            made_at = os.lstat(staging)
            identity = (made_at.st_dev, made_at.st_ino)
        made = staging / final.name                 # 移すのは中だけ（mkdtemp の権限と名前を持ち込まない）
        made.mkdir()
        if run_child(command(made), state) != 0 or not state["stopped"]:
            return False
        with oscompat.hold_signals():               # 移すのは途中で切らない
            try:
                if move_whole(made, final):
                    return True
                if step_id == "chrome":
                    return move_chrome_versions(made, final)
                if occupied:
                    return swap_folder(made, final)
            except oscompat.RenameUnsupported:
                say("  この場所では、置き換えずに確定できません。環境変数 QUICK_SLIDE_HOME で別の場所を指してください。")
                return False
        say(f"  入れている間に {final} に中身ができたので、置きませんでした。もう一度 --setup を流してください。")
        return False
    finally:
        if staging is not None:
            with oscompat.hold_signals():
                if state["stopped"]:
                    remove_own(staging, identity)
                else:                               # 子が残っているかもしれない
                    quietly(f"  子を止められたか分からないので、一時のフォルダを残しました: {staging}")


def setup(home: Path, *, yes: bool) -> int:
    rep, facts = doctor(home)
    print_report(rep, home)
    steps, manual = plan_steps(rep, facts, home)
    say()
    if steps:
        say("入れるもの（管理者の権限は要りません。全体には入れません）:")
        for i, st in enumerate(steps, 1):
            say(f"  {i}. {st['what']}")
            if st.get("cmd"):
                say(f"     $ {' '.join(st['cmd'])}")
    else:
        say("Quick Slide が入れるものはありません。")
    if manual:
        say("自分ですること（Quick Slide は代わりにしません）:")
        for m in manual:
            say(f"  - {m}")
    done: list[dict[str, Any]] = []
    if steps and not yes and not ask("上のものを入れますか？"):
        say("入れませんでした（--yes を付けると聞かずに入れます）。")
        emit({"status": "setup", "ok": False, "installed": [], "planned": [s["id"] for s in steps], "manual": manual,
              "home": str(home), "ready": rep.ready(), "message": "入れていません（確かめてから --setup --yes）"})
        return EXIT_FAILED
    open_slide_module()
    from slidecore import oscompat
    restore = oscompat.exit_on_stop()   # 止められても、起こした npm などの組を止めて終わる
    try:
        for st in steps:
            if st["id"] == "chrome":
                if browsers_command(st, facts.get("npm"), facts.get("node")) is None:
                    say("  Chrome を入れるコマンド（@puppeteer/browsers）が見つかりません。puppeteer-core を先に入れてください。")
                    done.append({"id": st["id"], "ok": False})
                    continue
            say(f"→ {st['what']}")
            if st["id"] == "chrome":
                ok = run_install("chrome", lambda to: browsers_command(dict(st, path=str(to)), facts.get("npm"), facts.get("node")),
                                 Path(st["path"]))
            elif st["id"] == "puppeteer-core":
                final = home / "engines" / "html-slide" / "node"
                ok = run_install("puppeteer-core", lambda to: [str(to) if a == str(final) else a for a in st["cmd"]], final)
            else:
                ok = run_child(st["cmd"], {"stopped": True}) == 0
            done.append({"id": st["id"], "ok": ok})
            say("  できました" if ok else "  入れられませんでした（上の出力を見てください）")
    finally:
        restore()
    say()
    rep2, _ = doctor(home)
    print_report(rep2, home)
    ready = rep2.ready()
    ok = all(d["ok"] for d in done) and ready["pages"]
    emit({"status": "setup", "ok": ok, "installed": done, "manual": manual, "home": str(home), "ready": ready,
          "checks": rep2.items})
    return EXIT_OK if ok else EXIT_FAILED


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="quick_slide_setup.py", description="Quick Slide の導入の確かめ（--doctor）と入れる（--setup）")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--doctor", action="store_true", help="何が揃っていて何が足りないかを出す（既定。何も書かない）")
    g.add_argument("--setup", action="store_true", help="管理者の権限なしで入れられるものを Quick Slide の置き場に入れる")
    p.add_argument("--yes", action="store_true", help="--setup で聞かずに入れる（会話で利用者に聞いてから使う）")
    p.add_argument("--open-slide", action="store_true", help="--setup で open-slide の作業場所だけを作る")
    p.add_argument("--home", help=f"道具の置き場（既定: ${ENV_HOME} または ~/.quick-slide）")
    args = p.parse_args(argv)
    if args.yes and not args.setup:
        emit({"status": "error", "code": "yes_without_setup", "message": "--yes は --setup と一緒に使います。"})
        return EXIT_INPUT
    if args.open_slide and not args.setup:
        emit({"status": "error", "code": "open_slide_without_setup", "message": "--open-slide は --setup と一緒に使います。"})
        return EXIT_INPUT
    home = data_root(args.home)
    if args.open_slide:
        return setup_open_slide(home)
    if args.setup:
        return setup(home, yes=args.yes)
    rep, _ = doctor(home)
    check_open_slide(rep, home)
    print_report(rep, home)
    ready = rep.ready()
    ok = ready["pages"]
    emit({"status": "doctor", "ok": ok, "ready": ready, "home": str(home), "checks": rep.items,
          "setup": None if ok else SETUP_CMD, "inside_codex": inside_codex()})
    return EXIT_OK if ok else EXIT_FAILED


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.append(str(Path(__file__).resolve().parents[3] / "core"))
    from slidecore.oserrors import close_uncaught
    close_uncaught()
    for _out in (sys.stdout, sys.stderr):   # Windows の既定（cp932・\r\n）でなく UTF-8・\n で出す。読むのはエージェント
        _out.reconfigure(encoding="utf-8", newline="\n")
    raise SystemExit(main())
