"""絵のページを、open-slide の作業場所のデッキに足す（`image_slide.py open-slide`・docs/adr/0057）。
`--page` を付けると、既にあるページ 1 枚を描き直して、画像の指定だけを差し替える（docs/adr/0061）。

流れ: 台本から注文を組む → 作業場所とデッキを確かめる（書けない形なら描かない）→ 絵を描く（codex・hand）→ 16:9 にそろえて
ロゴを焼く → 新しい名前で assets/ に置く → index.tsx を書く直前に読み直して、足すページの分だけ挿入し、一度に置き換える。

1 回の実行には ID が付く。描いた絵と記録は、置き場（places.open_slide_run）に残り、`--resume <ID>` で続きから流せる。
描けた絵は描き直さず、仕上げた絵は作り直さず、追記済みのページは足さない。

差し替えの流れ: デッキのページ番号で対象を固定する（部品の名前・import・画像の中身）→ 台本の 1 枚を描く → 新しい名前で
assets/ に置く → 書く直前に対象を部品の名前で確かめ直して、画像の import の文字だけを置き換える。前の絵は、この口が付けた名前で
どこからも参照されておらず、前の実行の final/ に控えがあるときだけ消す。

終了コード: 0=全部足した・差し替えた / 1=足せなかったページがある・書けなかった・描く間に対象が変わった /
2=台本・引数・作業場所・指定したページの誤り / 4=依存不足・認証
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import sys
import tempfile
import time
import types
from pathlib import Path

import _core  # noqa: F401  芯を import の道に足す
import compose as C
import layout as L
import open_slide_tsx as T
import prompt as P
import script_io as S
import styles as ST
from slidecore import browser as B
from slidecore import imagegen as IG
from slidecore import open_slide_workspace as WS
from slidecore import oscompat as OS
from slidecore import painter as PT
from slidecore import places as PL
from slidecore.open_slide_workspace import Stop
from slidecore.oserrors import describe, describe_link

SKILL = "image-slide"
CLI_ENV = ("IMAGE_SLIDE_CODEX",)
SHAPE = "landscape, about 1.78:1 (width:height)"
QUIET = 1.5            # open-slide は画面の保存の直後の変更を通知しないので、直前の保存からこれだけ待つ（ADR 0056）
WRITE_LIMIT = 30       # 書き換わり続けるデッキには、これだけ待ってやめる
NOW, SLEEP = time.time, time.sleep
CREATED = lambda: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())   # noqa: E731
RUN_ID = re.compile(r"[0-9a-f]{12}")
# 続きで同じ注文を組み直すのに要る引数（パスは、始めたときの作業フォルダに対する絶対パスにして残す）
ARGS = ("script", "theme", "logo", "logo_white", "logo_position", "watermark", "ref", "style", "style_note", "image_look", "layout")
PATH_ARGS = ("script", "logo", "logo_white", "ref", "style", "layout")   # theme の相対パスは、台本のフォルダから読む
REPLACE_ARGS = ("page", "script_page", "note", "remake")      # 差し替えの指定。0 や空の文字も「指定した」と数える
MADE = re.compile(r"qs-([0-9a-f]{12})-p(\d{2,})\.png")          # asset_name() が付ける名前
SOURCES = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts", ".mdx")
# 名前を書かずに assets をまとめて読む書き方
BULK = re.compile(r"import\.meta\.glob|require\.context|assets/[^'\"`\r\n]*\$\{")
# assets/ を含む文字列（直前の引用符から、次の引用符か行末まで）と、ファイル名を書き切ったとみなす終わり方
ASSET_TEXT = re.compile(r"""["'`]([^"'`\r\n]*assets/[^"'`\r\n]*)""")
WHOLE_NAME = re.compile(r"\.(png|jpe?g|gif|webp|avif|svg|mp4|webm|mp3|wav|m4a|json|woff2?|ttf|otf|pdf|css|txt|md)([?#].*)?$", re.IGNORECASE)
# assets/ の直後がこれ（と文字・数字）か文字列の終わりならパス。ほかは文章（「assets/, ready to import」）とみなす
PATH_MARKS = "/_-.$%~@+=!#&([{*?"
ESCAPE = re.compile(r"\\(?:x([0-9a-fA-F]{2})|u([0-9a-fA-F]{4})|u\{([0-9a-fA-F]+)\})")
RETRY = object()


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


# --- 作業場所 ----------------------------------------------------------------------------

class Workspace:
    """open-slide の作業場所と、足す先のデッキ。開くたびに確かめ、設定は実行しない。"""

    def __init__(self, path: str, deck_id: str):
        self.root, self.core, self.node = WS.check(path, deck_id)
        self.deck_id = deck_id
        try:
            self.slides = T.slides_dir(self.parse((self.root / "open-slide.config.ts").read_bytes()))
        except T.Refused as e:
            raise Stop(f"open-slide.config.ts: {e}")
        self.deck = self.root / self.slides / deck_id
        self.assets = self.deck / "assets"
        self.index = self.deck / "index.tsx"
        self.check_place()

    def parse(self, source: bytes) -> dict:
        return T.run_parser(self.node, self.core, source)

    def check_place(self) -> None:
        """書く先が作業場所の中にあること。書く直前にもう一度確かめる。"""
        if self.index.is_symlink():
            raise Stop(f"index.tsx がシンボリックリンクなので書かない: {self.index}")
        for p in (self.deck, self.assets, self.index):
            if not p.resolve().is_relative_to(self.root):
                raise Stop(f"書く先が作業場所の外を指している: {p}")
        others = [self.deck / f"index.{x}" for x in ("ts", "jsx", "js")]
        if not self.index.exists() and any(p.exists() for p in others):
            raise Stop(f"デッキに index.tsx でない index がある: {self.deck}")

    def check_deck(self) -> None:
        """いまのデッキに足せる形か（描く前に確かめる。読めないデッキのために絵の枠を使わない）。"""
        if not self.index.exists():
            return
        try:
            T.read_deck(self.parse(self.index.read_bytes()))
        except T.Refused as e:
            raise Stop(f"{self.index} には書かない: {e}")


# --- 置く・書く --------------------------------------------------------------------------

@contextlib.contextmanager
def written(path: Path, data: bytes, mode: int | None = None):
    """path と同じフォルダの一時ファイルに書き切って渡す。残っていれば後で消す。"""
    if mode is None:
        mask = os.umask(0)
        os.umask(mask)
        mode = 0o666 & ~mask
    fd, tmp = tempfile.mkstemp(prefix=".qs-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        yield tmp
    finally:
        OS.unlink(tmp)          # Windows では、つかまれていて一瞬消せないことがある


def put(path: Path, data: bytes, mode: int | None = None, check=None) -> bool:
    """書き切ってから、一度に置き換える。check が偽なら置き換えずに False。"""
    with written(path, data, mode) as tmp:
        if check and not check():
            return False
        OS.replace(tmp, path)
        return True


def create(path: Path, data: bytes) -> bool:
    """無いときだけ作る。何かがすでにあれば、触らずに False。

    書き切った一時ファイルをハードリンクで置くので、途中の内容がこの名前に現れない。
    ハードリンクを使えない場所では、何も作らずに止める。"""
    with written(path, data) as tmp:
        try:
            os.link(tmp, path)
        except FileExistsError:
            return False
        except OSError as e:
            raise Stop(describe_link(e, path), 1)
    return True


def place_asset(ws: Workspace, name: str, final: Path) -> None:
    """仕上げた絵を assets/ に置く。同じ名前があるのは、中身が同じとき（続きの実行）だけ。上書きしない。"""
    ws.assets.mkdir(parents=True, exist_ok=True)
    ws.check_place()
    to, data = ws.assets / name, final.read_bytes()
    if not create(to, data) and (to.is_symlink() or to.read_bytes() != data):
        raise Stop(f"assets/{name} に別の中身がある。上書きしないのでやめた", 1)


def edit_index(ws: Workspace, edit):
    """index.tsx を 1 回書き換えてみる。edit(読んだ bytes) は (書く bytes か None, 返す値)。

    直前の保存から QUIET 秒は待ち、一時ファイルを書き切ってから、読んだときと変わっていないことを見て置き換える。
    待った・置き換える前に変わったときは RETRY（呼ぶ側が読み直す）。"""
    st = ws.index.stat()
    age = NOW() - st.st_mtime
    if age < QUIET:
        SLEEP(min(QUIET - age, QUIET) + 0.05)
        return RETRY
    old = ws.index.read_bytes()
    new, result = edit(old)
    if new is None:
        return result

    def unchanged() -> bool:
        ws.check_place()
        now = ws.index.stat()
        return (now.st_mtime_ns, now.st_size) == (st.st_mtime_ns, st.st_size) and ws.index.read_bytes() == old

    return result if put(ws.index, new, mode=st.st_mode & 0o777, check=unchanged) else RETRY


def write_deck(ws: Workspace, pages: list[dict], title: str, theme: str | None) -> tuple[list[dict], bool]:
    """pages（{file, final, alt, notes}）をデッキに足す。(すでに index.tsx にあって足さなかったページ, デッキを作ったか)。"""
    def add(old: bytes):
        here = [p for p in pages if p["file"].encode("ascii") in old]
        todo = [p for p in pages if p not in here]
        if not todo:
            return None, here
        before = ws.parse(old)
        new = T.add_pages(old, before, todo)
        T.check_result(before, ws.parse(new), todo)
        for p in todo:
            place_asset(ws, p["file"], p["final"])
        return new, here

    deadline = time.monotonic() + WRITE_LIMIT
    while time.monotonic() < deadline:
        ws.check_place()
        if not ws.index.exists():
            for p in pages:
                place_asset(ws, p["file"], p["final"])
            data = T.new_deck(title, CREATED(), theme, pages)
            T.read_deck(ws.parse(data))
            if create(ws.index, data):
                return [], True
            continue                                    # 先に作られた。そのデッキへの追記にする
        here = edit_index(ws, add)
        if here is not RETRY:
            return here, False
    raise Stop("デッキが書き換わり続けているので、書くのをやめた", 1)


# --- 1 ページの差し替え ------------------------------------------------------------------

def picture(ws: Workspace, name: str) -> bytes:
    """assets/ の中の通常のファイルの中身。作業場所の外を指すもの・リンクは読まない。"""
    ws.check_place()
    path = ws.assets / name
    if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(ws.root):
        raise Stop(f"画像が通常のファイルではない: {path}", 1)
    return path.read_bytes()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def find_target(ws: Workspace, source: bytes, rep: dict) -> tuple[dict, dict]:
    """始めたときに固定した部品のページ。番号は使わない（並べ替えてあってもよい）。(解析, 対象)。"""
    ast = ws.parse(source)
    return ast, T.read_target(ast, source, component=rep["component"])


def same_target(ws: Workspace, target: dict, rep: dict) -> None:
    if (target["local"], target["source"]) != (rep["local"], rep["source"]) or sha(picture(ws, target["name"])) != rep["sha256"]:
        raise Stop(f"描く間に、{target['component']} のページの画像の指定か中身が変わったので、差し替えない", 1)


def applied(ws: Workspace, target: dict, new_file: str, final: Path) -> bool:
    """対象が、もうこの実行の絵を指しているか（書いた直後に止まった実行の続き）。"""
    if target["name"] != new_file:
        return False
    if not final.is_file() or picture(ws, new_file) != final.read_bytes():
        raise Stop(f"assets/{new_file} が、この実行で仕上げた絵と違う", 1)
    return True


def write_replaced(ws: Workspace, rep: dict, new_file: str, final: Path) -> int:
    """対象のページの画像の指定を差し替える。返すのは、書いた時点のページ番号。"""
    new_source = f"./assets/{new_file}"

    def swap(old: bytes):
        before, target = find_target(ws, old, rep)
        if applied(ws, target, new_file, final):
            return None, target["number"]
        same_target(ws, target, rep)
        new = T.replace_image(old, target, new_source)
        T.check_replaced(before, ws.parse(new), target, new_source)
        place_asset(ws, new_file, final)
        return new, target["number"]

    deadline = time.monotonic() + WRITE_LIMIT
    while time.monotonic() < deadline:
        ws.check_place()
        number = edit_index(ws, swap)
        if number is not RETRY:
            return number
    raise Stop("デッキが書き換わり続けているので、書くのをやめた", 1)


def unescaped(text: str) -> str:
    """ソースの \\xHH・\\uHHHH・\\u{…} のうち、ASCII になるものを戻す（ファイル名と assets/ は ASCII）。"""
    def one(m: re.Match) -> str:
        code = int(m.group(1) or m.group(2) or m.group(3), 16)
        return chr(code) if code < 0x80 else m.group(0)

    return ESCAPE.sub(one, text)


def unfinished(part: str) -> bool:
    """assets/ を含む文字列が、ファイル名を組み立てる書きかけか（`${` を含む・パスなのに拡張子まで書いていない）。"""
    if "${" in part:
        return True
    after = (part[m.end():m.end() + 1] for m in re.finditer("assets/", part))
    return not WHOLE_NAME.search(part) and any(not c or c.isalnum() or c in PATH_MARKS for c in after)


def reads_by_parts(data: bytes, name: str) -> bool:
    """ソースが、エスケープした名前で読むか、名前を書き切らずに assets を読む（組み立てる・まとめて読む）。"""
    wide = data.startswith((b"\xff\xfe", b"\xfe\xff"))
    raw = data.decode("utf-16" if wide else "utf-8", errors="replace")
    for text in (raw, unescaped(raw)):
        if name in text or BULK.search(text):
            return True
        if any(unfinished(part) for part in ASSET_TEXT.findall(text)):
            return True
    return False


def mentioned(root: Path, old: Path) -> bool:
    """作業場所のどこかが old の名前を書いている・リンクで指している・assets を組み立てて読む・確かめきれない、なら True。
    読めなければ OSError。"""
    needles = [old.name.encode(codec) for codec in ("utf-8", "utf-16-le", "utf-16-be")]

    def fail(e: OSError):
        raise e

    def walked(link: Path) -> bool:
        """リンクの先が、辿る範囲の中にある（作業場所の中の実体として読む。.claude/skills はこの形）。"""
        to = link.resolve()
        base = root.resolve()
        if not to.is_relative_to(base):
            return False
        parts = to.relative_to(base).parts
        return not ({"node_modules", ".git"} & set(parts) or parts[:1] == ("dist",))

    for folder, dirs, files in os.walk(root, onerror=fail):
        here = Path(folder)
        dirs[:] = [d for d in dirs if d not in ("node_modules", ".git") and not (here == root and d == "dist")]
        if any((here / d).is_symlink() and not walked(here / d) for d in dirs):
            return True                         # リンクの先は辿らないので、確かめきれない
        for path in (here / f for f in files):
            if not path.is_file() or (path.is_symlink() and os.path.samefile(path, old)):
                return True
            data = path.read_bytes()
            if any(n in data for n in needles) or (path.suffix in SOURCES and reads_by_parts(data, old.name)):
                return True
    return False


def remove_old(ws: Workspace, rep: dict, new_file: str) -> Path | None:
    """差し替える前の絵を消す。条件は、この口が付けた名前・始めたときの中身のまま・前の実行の final/ に同じ中身の控えがある・
    どこからも参照されていない。消したら控えの場所。残すなら None（消せないときは警告する）。"""
    name = rep["source"].rsplit("/", 1)[1]
    made = MADE.fullmatch(name)
    path = ws.assets / name
    if not made or name == new_file or not os.path.lexists(path):
        return None
    try:
        data = picture(ws, name)
        backup = PL.open_slide_run(made.group(1)) / "final" / f"p{made.group(2)}.png"
        if sha(data) != rep["sha256"] or backup.is_symlink() or not backup.is_file() or backup.read_bytes() != data:
            return None
        if mentioned(ws.root, path):
            return None
        OS.unlink(path)
    except (Stop, OSError) as e:
        why = describe(e, "確かめるか消すのに失敗した") if isinstance(e, OSError) else e
        log(f"警告: 前の絵は残す: {why}")
        return None
    return backup


def prepare_replace(a, host, pl: dict, ws: Workspace) -> tuple[dict, Path | None]:
    """描く前の確かめ。(記録に残す指定, 微修正の土台にする原画)。何も書かない。"""
    if not ws.index.exists():
        raise Stop(f"差し替えるデッキが無い: {ws.index}")
    no = a.page if a.script_page is None else a.script_page
    if no > len(pl["pages"]):
        raise Stop(f"台本の {no} 枚目は無い（台本は {len(pl['pages'])} 枚。--script-page で指定できる）")
    source = ws.index.read_bytes()
    try:
        target = T.read_target(ws.parse(source), source, number=a.page)
    except T.Refused as e:
        raise Stop(f"{ws.index} には書かない: {e}")
    try:
        current = picture(ws, target["name"])
    except Stop as e:
        raise Stop(str(e))                                  # 描く前の誤りは rc=2
    mode = "new" if a.note is None else "remake" if a.remake else "minor"
    base = None
    if mode == "minor":
        made = MADE.fullmatch(target["name"])
        old = PL.open_slide_run(made.group(1)) if made else None
        final = old / "final" / f"p{made.group(2)}.png" if old else None
        raw = old / "assets" / "gen" / f"p{made.group(2)}-image.png" if old else None
        if not (final and final.is_file() and final.read_bytes() == current and drawn(raw)):
            raise Stop(f"{a.page} ページ目の今の絵の原画が確かめられないので、微修正の土台が無い。--remake --note で作り直す")
        base = raw
        refs = len(pl["pages"][no - 1]["refs"]) + 1
        if refs > host.MAX_REFS:
            raise Stop(f"台本の {no} 枚目: 参照画像が土台を足して {refs} 枚（上限 {host.MAX_REFS} 枚）。--remake --note で作り直す")
    return {"page": a.page, "script_page": no, "mode": mode, "note": a.note, "component": target["component"],
            "local": target["local"], "source": target["source"], "sha256": sha(current), "alt": target["alt"],
            "base_sha256": sha(base.read_bytes()) if base else None, "done": False}, base


def announce(rep: dict, pl: dict) -> None:
    """何を何で描き直すかを、描く前に言う（台本のページの取り違えに気づけるように）。"""
    no = rep["script_page"]
    print(f"デッキの {rep['page']} ページ目（今の alt「{rep['alt']}」）を、台本の {no} 枚目（見出し「{pl['pages'][no - 1]['alt']}」）で描き直す",
          flush=True)
    made = MADE.fullmatch(rep["source"].rsplit("/", 1)[1])
    if made and int(made.group(2)) != no:
        log(f"警告: 今の画像は台本の {int(made.group(2))} 枚目で作った名前だが、台本の {no} 枚目で描く。違うときは --script-page で指定する")


def order_revision(rep: dict, pl: dict, run_dir: Path) -> None:
    """追加の言葉と土台を、描く指示に足す。始めも続きも、記録から同じように組む。"""
    if rep["note"] is None:
        return
    pg = pl["pages"][rep["script_page"] - 1]
    base_no = None
    if rep["mode"] == "minor":
        base = run_dir / "base.png"
        if not base.is_file() or sha(base.read_bytes()) != rep["base_sha256"]:
            raise Stop(f"土台の絵が、始めたときと違う: {base}", 1)
        pg["refs"] = [*pg["refs"], base]
        base_no = len(pg["refs"])
    pg["text"] += "\n\n" + P.revision_part(rep["mode"], rep["note"], base_no)


def say_calls(host, cfg: dict, drawing: int, retries: int) -> None:
    """描く前に、描き手を呼ぶ回数の上限を言う。"""
    if PT.chosen(cfg) == PT.HAND:
        log(f"描く {drawing} 枚。描き手は hand なので、ここからは呼ばない（呼び出し 0 回）")
    else:
        log(host.redraw_note(drawing, retries))


def replace_page(a, host, pl: dict, ws: Workspace, run_dir: Path, record: dict, cfg: dict) -> int:
    run_id, rep = record["id"], record["replace"]
    if rep["done"]:
        print("この実行の差し替えは、終わっている")
        return 0
    pg = pl["pages"][rep["script_page"] - 1]
    new_file = asset_name(run_id, pg["no"])
    final = run_dir / "final" / f"p{pg['no']:02d}.png"
    again = f"続きは: image_slide.py open-slide --resume {run_id}"
    rc = 0
    try:
        ws.check_place()
        target = find_target(ws, ws.index.read_bytes(), rep)[1]
        if applied(ws, target, new_file, final):
            number = target["number"]
        else:
            same_target(ws, target, rep)
            order_revision(rep, pl, run_dir)
            if not drawn(raw_path(run_dir, pg["no"])):
                say_calls(host, cfg, 1, a.retries)
                rc = draw(host, pl, run_dir, [pg], cfg, a.parallel, a.retries)
            if not drawn(raw_path(run_dir, pg["no"])):
                say_failed([pg], run_dir, cfg)
                log("index.tsx は変えていない")
                print(again, file=sys.stderr)
                return rc or 1
            compose(host, pl, run_dir, [pg], cfg)
            number = write_replaced(ws, rep, new_file, final)
        rep["done"] = True
        save_record(run_dir, record)
    except (Stop, T.Refused, OSError) as e:
        why = describe(e, "書けなかった") if isinstance(e, OSError) else e
        print(f"NG: 差し替えられなかった: {why}", file=sys.stderr)
        print(again, file=sys.stderr)
        return 4 if rc == 4 else e.rc if isinstance(e, Stop) else 1
    backup = remove_old(ws, rep, new_file)
    old = f"前の絵は消した。控え: {backup}" if backup else "前の絵は assets/ に残る"
    print(f"差し替えた: デッキの {number} ページ目の画像 → {ws.index}（{old}）")
    print("ページの alt とノートは変えていない")
    if ws.slides != "slides":
        print("注: slidesDir を変えた作業場所では、open-slide 2.6.0 の Design パネルの保存が効かない")
    print("画面で同じデッキを開いているときは、再読み込みしてください")
    return rc


# --- 実行の記録 --------------------------------------------------------------------------

def save_record(run_dir: Path, record: dict) -> None:
    put(run_dir / "run.json", (json.dumps(record, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))


def raw_path(run_dir: Path, no: int) -> Path:
    return run_dir / "assets" / "gen" / f"p{no:02d}-image.png"


def drawn(path: Path) -> bool:
    """絵として読めるか。置かれたファイルは、読めなくても消さない。"""
    from PIL import Image
    if not path.is_file():
        return False
    try:
        with Image.open(path) as im:
            im.load()
    except Exception:
        log(f"警告: 絵として読めない（置き直す）: {path}")
        return False
    return True


def asset_name(run_id: str, no: int) -> str:
    return f"qs-{run_id}-p{no:02d}.png"


def absolute_args(a) -> dict:
    out = {k: getattr(a, k, None) for k in ARGS}
    for k in PATH_ARGS:
        def full(v):
            q = Path(v).expanduser()
            return str(q.resolve()) if v not in ST.BUILTIN and q.is_file() else v      # 画風は、名前のこともある
        v = out[k]
        out[k] = [full(x) for x in v] if isinstance(v, list) else full(v) if v else v
    return out


def fingerprint(pl: dict) -> str:
    """仕上がりと、書く中身を決めるもの。続きを流すまでに変わっていれば断る。"""
    def file_hash(p):
        return hashlib.sha256(Path(p).read_bytes()).hexdigest() if p else None
    theme = {k: v for k, v in pl["theme"].items() if k != "font_files"}
    what = [pl["deck"]["title"], pl["deck"]["footer"], theme, pl["logo_position"], file_hash(pl["logo"]), file_hash(pl.get("logo_white")),
            [[pg["no"], pg["key"], pg["notes"], pg["alt"], pg["chrome"]] for pg in pl["pages"]]]
    return hashlib.sha256(json.dumps(what, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


# --- 描く・仕上げる ----------------------------------------------------------------------

def draw(host, pl: dict, run_dir: Path, todo: list[dict], cfg: dict, parallel: int | None, retries: int) -> int:
    """まだ絵の無いページを描く。返すのは 0 か 4（認証・道具）。描けたかは、絵のファイルで見る。"""
    deck, theme = pl["deck"], pl["theme"]
    if PT.chosen(cfg) == PT.HAND:
        log("ここでは描かない（描き手は hand）。次の注文のとおりに描いて、置く先に PNG を置く")
        for pg in todo:
            to = raw_path(run_dir, pg["no"])
            to.parent.mkdir(parents=True, exist_ok=True)
            slot = {"page": f"p{pg['no']:02d}", "slot": "image", "shape": SHAPE}
            f = PT.order(run_dir, slot, pg["text"], pg["refs"], to)
            print(f"注文: {f}\n  置く先: {to}", flush=True)
        return 0

    font = C.font_path(theme, cfg)
    logo = (C.load_logo(pl["logo"], run_dir, pl.get("logo_white"), L.row_mid(bool(deck["footer"])))
            if pl["logo"] and any(pg["bleed"] for pg in todo) else None)
    jobs = []
    for pg in todo:
        def finish(cand: Path, pg=pg) -> dict | None:
            """返った絵が、帯や下の行に載せる文字を読めるか。だめなら描き直しの理由（回数が尽きたら板や地を敷く）。"""
            im, _ = C.normalize(cand, theme["background"])
            if pg["needs_band"]:
                band = C.band_check(im)
                if not band["ok"]:
                    return {"notice": C.band_notice(band)}
            if pg["bleed"]:
                chrome = C.chrome_check(im, host.bottom_row(im, pg, deck, pl, theme, font, logo)["boxes"], theme)
                if not chrome["ok"]:
                    return {"notice": host.chrome_notice(chrome)}
            return None

        raw_path(run_dir, pg["no"]).parent.mkdir(parents=True, exist_ok=True)
        jobs.append({"slot": {"page": f"p{pg['no']:02d}", "slot": "image", "prompt": pg["alt"], "shape": SHAPE, "role": "", "scene": "",
                              "clear": False, "key": pg["key"], "style": pl["style"]["name"], "finish": finish},
                     "text": pg["text"], "refs": pg["refs"], "dest": str(raw_path(run_dir, pg["no"])), "lead": None})
    rc, _ = IG._draw(types.SimpleNamespace(root=run_dir), jobs, parallel, retries, skill=SKILL, cli_env=CLI_ENV)
    return 4 if rc == 4 else 0


def compose(host, pl: dict, run_dir: Path, pages: list[dict], cfg: dict) -> None:
    """描けた絵を仕上げて final/ に残す。一度仕上げた絵は作り直さない（assets/ に置いた絵と同じ中身のままにする）。"""
    deck, theme = pl["deck"], pl["theme"]
    todo = [pg for pg in pages if not (run_dir / "final" / f"p{pg['no']:02d}.png").is_file()]
    if not todo:
        return
    (run_dir / "final").mkdir(parents=True, exist_ok=True)
    watermark = pl["watermark"]
    fonts = {"font_file": C.font_path(theme, cfg), "watermark": watermark,
             "wm_font": C.font_path(theme, cfg, "regular") if watermark else None}
    logo = C.load_logo(pl["logo"], run_dir, pl.get("logo_white"), L.row_mid(bool(deck["footer"]))) if pl["logo"] else None
    with tempfile.TemporaryDirectory(prefix="open-slide-base.") as base:
        for pg in todo:
            pg["raw"] = raw_path(run_dir, pg["no"])
            shown = host.compose_page(pg, pl, Path(base), logo=logo, **fonts)
            data = io.BytesIO()
            shown.save(data, "PNG")
            put(run_dir / "final" / f"p{pg['no']:02d}.png", data.getvalue())


# --- 入口 --------------------------------------------------------------------------------

def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="image_slide.py open-slide",
                                 description="絵のページを、open-slide の作業場所のデッキに全面 1 枚のページとして足す")
    ap.add_argument("--workspace", help="open-slide の作業場所（package.json と open-slide.config.ts のあるフォルダ。省けば Quick Slide の既定の場所）")
    ap.add_argument("--deck", help="足す先のデッキの ID（無ければ新しく作る）")
    ap.add_argument("--script", help="台本（JSON。deck の口と同じ）")
    ap.add_argument("--open-slide-theme", help="新しいデッキの meta.theme（open-slide のテーマの ID。省けば付けない）")
    ap.add_argument("--theme", help="色（default / forest / warm / テーマの YAML）。相対パスは台本のあるフォルダから解決")
    ap.add_argument("--logo", help="ロゴの画像（PNG・JPEG）。絵に焼く")
    ap.add_argument("--logo-white", help="公式の白いロゴ（任意）")
    ap.add_argument("--logo-position", choices=list(L.LOGO_POSITIONS), help="ロゴを置く角（既定 bottom-right）")
    ap.add_argument("--watermark", help="透かしの文字")
    ap.add_argument("--ref", action="append", help="全ページに添える参照画像。何度でも")
    ap.add_argument("--style", help="スタイル（visual・standard・YAML。1 枚に凝縮するものは使えない）")
    ap.add_argument("--style-note", help="スタイルへの追加の注文")
    ap.add_argument("--image-look", choices=list(ST.IMAGE_LOOKS), help="絵の部分の画風")
    ap.add_argument("--layout", action="append", help="持ち込みのレイアウト（YAML）。何度でも")
    ap.add_argument("--page", type=int, help="差し替えるページ（デッキの 1 から数えた番号）。付けなければページを足す")
    ap.add_argument("--script-page", type=int, help="描くのに使う台本のページ（省けば --page と同じ番号）")
    ap.add_argument("--note", help="差し替える絵の直しの指示（今の絵を土台にする）")
    ap.add_argument("--remake", action="store_true", default=None, help="--note の直しで、今の絵を土台にせず作り直す")
    ap.add_argument("--parallel", type=int, help="同時に描く数")
    ap.add_argument("--retries", type=int, default=1, help="1 枚ごとの描き直しの回数（既定 1）")
    ap.add_argument("--resume", metavar="実行ID", help="前の実行の続き（ほかは --parallel と --retries だけ）")
    return ap


def main(argv: list[str], host) -> int:
    a = parser().parse_args(argv)
    try:
        return run(a, host)
    except (Stop, S.ScriptError) as e:
        print(f"NG: {e}", file=sys.stderr)
        return e.rc
    except T.Refused as e:
        print(f"NG: {e}", file=sys.stderr)
        return 2
    except ValueError as e:
        print(f"NG: {e}", file=sys.stderr)
        return 2
    except OSError as e:
        print(f"NG: {describe(e, '読み書きできなかった')}", file=sys.stderr)
        return 1


def run(a, host) -> int:
    cfg = S.load_config()
    if a.resume:
        extra = [k for k in (*ARGS, "workspace", "deck", "open_slide_theme") if getattr(a, k, None)]
        if extra or any(getattr(a, k) is not None for k in REPLACE_ARGS):
            raise Stop("--resume に足せるのは --parallel と --retries だけ")
        if not RUN_ID.fullmatch(a.resume):
            raise Stop(f"実行 ID の形ではない: {a.resume!r}")
        run_id, run_dir = a.resume, PL.open_slide_run(a.resume)
        try:
            record = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise Stop(f"その実行の記録が無い: {a.resume}")
        args = types.SimpleNamespace(**record["args"])
    else:
        if not (a.deck and a.script) or a.workspace == "":
            raise Stop("--deck・--script が要る（--workspace は省けば既定の作業場所。続きは --resume <実行ID>）")
        check_replace_args(a)
        if a.workspace is None:
            default = PL.open_slide_workspace()
            if not default.is_dir():
                raise Stop("open-slide の作業場所がありません。quick_slide_setup.py --setup --open-slide を実行してください。", 4)
            a.workspace = str(default)
        run_id, record = secrets.token_hex(6), None
        run_dir = PL.open_slide_run(run_id)
        args = types.SimpleNamespace(**absolute_args(a))

    pl = host.plan(args, cfg, page_numbers=False)
    if pl["style"].get("one_page"):
        raise Stop(f"スタイル {pl['style']['name']} は台本を 1 枚にまとめるので、ページを足す出し先では使えない")
    pl["watermark"] = args.watermark or ""
    for w in pl["warnings"]:
        log(f"警告: {w}")
    mark = fingerprint(pl)
    if record is None:
        ws = Workspace(a.workspace, a.deck)
        replace, base = None, None
        if a.page is None:
            ws.check_deck()
        else:
            replace, base = prepare_replace(a, host, pl, ws)
        record = {"id": run_id, "workspace": str(ws.root), "deck": ws.deck_id, "args": vars(args),
                  "theme": a.open_slide_theme, "fingerprint": mark, "added": []}
        run_dir.mkdir(parents=True)
        if replace:
            record["replace"] = replace
            if base:                    # raw_path() には置かない（描き終えた絵と見なされる）
                put(run_dir / "base.png", base.read_bytes())
        save_record(run_dir, record)
    else:
        if record["fingerprint"] != mark:
            raise Stop("台本・色・ロゴ・キャラの絵のどれかが、始めたときと変わっている。元に戻すか、残りのページを新しく実行する")
        ws = Workspace(record["workspace"], record["deck"])
    print(f"実行 ID: {run_id}", flush=True)
    if "replace" in record and not record["replace"]["done"]:
        announce(record["replace"], pl)

    fd = os.open(run_dir / "lock", os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600)
    try:
        if not OS.lock_nowait(fd):
            raise Stop("同じ実行が動いている", 1)
        step = replace_page if "replace" in record else advance
        return step(a, host, pl, ws, run_dir, record, cfg)
    finally:
        os.close(fd)


def check_replace_args(a) -> None:
    if a.page is None:
        if any(getattr(a, k) is not None for k in REPLACE_ARGS):
            raise Stop("--script-page・--note・--remake は --page と一緒に使う")
        return
    if a.page < 1 or (a.script_page is not None and a.script_page < 1):
        raise Stop("ページ番号は 1 から")
    if a.note is not None and not a.note.strip():
        raise Stop("--note が空")
    if a.remake and a.note is None:
        raise Stop("--remake は --note と一緒に使う（直しの言葉が無いときは、--page だけで台本から描き直す）")
    if a.open_slide_theme is not None:
        raise Stop("差し替えは meta を触らないので、--open-slide-theme は使えない")


def advance(a, host, pl: dict, ws: Workspace, run_dir: Path, record: dict, cfg: dict) -> int:
    run_id = record["id"]
    again = f"続きは: image_slide.py open-slide --resume {run_id}"
    waiting = [pg for pg in pl["pages"] if pg["no"] not in record["added"]]
    if not waiting:
        print("この実行のページは、すべて追記済み")
        return 0
    ws.check_deck()
    rc, failed = 0, []
    try:
        todo = [pg for pg in waiting if not drawn(raw_path(run_dir, pg["no"]))]
        say_calls(host, cfg, len(todo), a.retries)
        if todo:
            rc = draw(host, pl, run_dir, todo, cfg, a.parallel, a.retries)
        ready = [pg for pg in waiting if drawn(raw_path(run_dir, pg["no"]))]
        failed = [pg for pg in waiting if pg not in ready]
        if ready:
            compose(host, pl, run_dir, ready, cfg)
            pages = [{"file": asset_name(run_id, pg["no"]), "final": run_dir / "final" / f"p{pg['no']:02d}.png",
                      "alt": pg["alt"], "notes": pg["notes"]} for pg in ready]
            fresh = not ws.index.exists()
            if fresh:                       # このデッキは、この実行が作る（続きの実行の知らせに要る）
                record["created"] = True
                save_record(run_dir, record)
            skipped, made = write_deck(ws, pages, pl["deck"]["title"], record["theme"])
            here = {p["file"] for p in skipped}
            if not made and not skipped and not record["added"]:     # デッキは、ほかが作ったもの
                record.pop("created", None)
            record["added"] += [pg["no"] for pg in ready]
            save_record(run_dir, record)
            report(ws, [pg["no"] for pg in ready if asset_name(run_id, pg["no"]) not in here],
                   [pg["no"] for pg in ready if asset_name(run_id, pg["no"]) in here], record, made)
    except (Stop, T.Refused, OSError) as e:
        why = describe(e, "書けなかった") if isinstance(e, OSError) else e
        print(f"NG: デッキに足せなかった: {why}", file=sys.stderr)
        say_failed(failed, run_dir, cfg)
        print(again, file=sys.stderr)
        return 4 if rc == 4 else e.rc if isinstance(e, Stop) else 1
    say_failed(failed, run_dir, cfg)
    if failed:
        log(f"{again}（残りのページは末尾に入る。並べ替えは open-slide の画面で）")
        return rc or 1
    return rc


def say_failed(pages: list[dict], run_dir: Path, cfg: dict) -> None:
    """描けなかったページを 1 行ずつ言う。"""
    hand = PT.chosen(cfg) == PT.HAND
    for pg in pages:
        why = f"絵がまだ置かれていない（{raw_path(run_dir, pg['no'])}）" if hand else "描けなかった（理由は上の警告）"
        print(f"NG: {pg['no']}枚目: {why}", file=sys.stderr)


def report(ws: Workspace, added: list[int], already: list[int], record: dict, fresh: bool) -> None:
    theme = record["theme"]
    if added:
        print(f"足した: {', '.join(map(str, added))}枚目 → {ws.index}")
    if already:
        print(f"すでに index.tsx にあるので足していない: {', '.join(map(str, already))}枚目 → {ws.index}")
    if fresh and not theme:
        print("meta.theme は指定が無いので付けていない（--open-slide-theme で指定できる）")
    elif theme and not record.get("created"):
        print("デッキがすでにあるので、--open-slide-theme は使わない（meta は触らない）")
    if ws.slides != "slides":
        print("注: slidesDir を変えた作業場所では、open-slide 2.6.0 の Design パネルの保存が効かない")
    print("画面で同じデッキを開いているときは、再読み込みしてからノートを直す。書き出しは画面の Download（日本語の画面では「ダウンロード」）メニューか、quick-slide の slide.py export-open-slide から")
