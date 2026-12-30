"""絵のページを、open-slide の作業場所のデッキに足す（`image_slide.py open-slide`・docs/adr/0057）。

流れ: 台本から注文を組む → 作業場所とデッキを確かめる（書けない形なら描かない）→ 絵を描く（codex・hand）→ 16:9 にそろえて
ロゴを焼く → 新しい名前で assets/ に置く → index.tsx を書く直前に読み直して、足すページの分だけ挿入し、一度に置き換える。

1 回の実行には ID が付く。描いた絵と記録は、置き場（places.open_slide_run）に残り、`--resume <ID>` で続きから流せる。
描けた絵は描き直さず、仕上げた絵は作り直さず、追記済みのページは足さない。

終了コード: 0=全部足した / 1=足せなかったページがある・書けなかった / 2=台本・引数・作業場所の誤り / 4=依存不足・認証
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

import compose as C
import layout as L
import open_slide_tsx as T
import script_io as S
import styles as ST
from slidecore import browser as B
from slidecore import imagegen as IG
from slidecore import oscompat as OS
from slidecore import painter as PT
from slidecore import places as PL

SKILL = "image-slide"
CLI_ENV = ("IMAGE_SLIDE_CODEX",)
SHAPE = "landscape, about 1.78:1 (width:height)"
QUIET = 1.5            # open-slide は画面の保存の直後の変更を通知しないので、直前の保存からこれだけ待つ（ADR 0056）
WRITE_LIMIT = 30       # 書き換わり続けるデッキには、これだけ待ってやめる
NOW, SLEEP = time.time, time.sleep
CREATED = lambda: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())   # noqa: E731
RUN_ID = re.compile(r"[0-9a-f]{12}")
DECK_ID = re.compile(r"[A-Za-z0-9_-]+")
# 続きで同じ注文を組み直すのに要る引数（パスは、始めたときの作業フォルダに対する絶対パスにして残す）
ARGS = ("script", "theme", "logo", "logo_white", "logo_position", "watermark", "ref", "style", "style_note", "image_look", "layout")
PATH_ARGS = ("script", "logo", "logo_white", "ref", "style", "layout")   # theme の相対パスは、台本のフォルダから読む


class Stop(Exception):
    def __init__(self, msg: str, rc: int = 2):
        super().__init__(msg)
        self.rc = rc


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


# --- 作業場所 ----------------------------------------------------------------------------

class Workspace:
    """open-slide の作業場所と、足す先のデッキ。開くたびに確かめ、設定は実行しない。"""

    def __init__(self, path: str, deck_id: str):
        if not DECK_ID.fullmatch(deck_id):
            raise Stop(f"デッキの ID は英数字と - と _ だけ: {deck_id!r}")
        self.root = Path(path).expanduser().resolve()
        self.deck_id = deck_id
        try:
            package = json.loads((self.root / "package.json").read_text(encoding="utf-8"))
            declared = {**(package.get("dependencies") or {}), **(package.get("devDependencies") or {})}
        except (OSError, ValueError, AttributeError, TypeError):
            raise Stop(f"open-slide の作業場所ではない（package.json が読めない）: {self.root}")
        if "@open-slide/core" not in declared or not (self.root / "open-slide.config.ts").is_file():
            raise Stop(f"open-slide の作業場所ではない（@open-slide/core の依存と open-slide.config.ts が要る）: {self.root}")
        self.core = next((q.resolve() for base in (self.root, *self.root.parents)
                          if (q := base / "node_modules" / "@open-slide" / "core" / "package.json").is_file()), None)
        if self.core is None:
            raise Stop(f"作業場所に @open-slide/core が入っていない（npm install を済ませる）: {self.root}", 4)
        self.node = B.node()[0]
        if not self.node:
            raise Stop("node が見つからない（Node を入れる。場所は HTML_SLIDE_NODE でも指せる）", 4)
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
            raise Stop(f"この場所はハードリンクを使えないので、安全に置けない: {path}（{e.strerror or e}）", 1)
    return True


def place_asset(ws: Workspace, name: str, final: Path) -> None:
    """仕上げた絵を assets/ に置く。同じ名前があるのは、中身が同じとき（続きの実行）だけ。上書きしない。"""
    ws.assets.mkdir(parents=True, exist_ok=True)
    ws.check_place()
    to, data = ws.assets / name, final.read_bytes()
    if not create(to, data) and (to.is_symlink() or to.read_bytes() != data):
        raise Stop(f"assets/{name} に別の中身がある。上書きしないのでやめた", 1)


def write_deck(ws: Workspace, pages: list[dict], title: str, theme: str | None) -> tuple[list[dict], bool]:
    """pages（{file, final, alt, notes}）をデッキに足す。(すでに index.tsx にあって足さなかったページ, デッキを作ったか)。"""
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
        st = ws.index.stat()
        age = NOW() - st.st_mtime
        if age < QUIET:
            SLEEP(min(QUIET - age, QUIET) + 0.05)
            continue
        old = ws.index.read_bytes()
        here = [p for p in pages if p["file"].encode("ascii") in old]
        todo = [p for p in pages if p not in here]
        if not todo:
            return here, False
        before = ws.parse(old)
        new = T.add_pages(old, before, todo)
        T.check_result(before, ws.parse(new), todo)
        for p in todo:
            place_asset(ws, p["file"], p["final"])

        def unchanged() -> bool:
            ws.check_place()
            now = ws.index.stat()
            return (now.st_mtime_ns, now.st_size) == (st.st_mtime_ns, st.st_size) and ws.index.read_bytes() == old

        if put(ws.index, new, mode=st.st_mode & 0o777, check=unchanged):
            return here, False
    raise Stop("デッキが書き換わり続けているので、書くのをやめた", 1)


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
    ap.add_argument("--theme", help="色（default / forest / warm / テーマの YAML）")
    ap.add_argument("--logo", help="ロゴの画像（PNG・JPEG）。絵に焼く")
    ap.add_argument("--logo-white", help="公式の白いロゴ（任意）")
    ap.add_argument("--logo-position", choices=list(L.LOGO_POSITIONS), help="ロゴを置く角（既定 bottom-right）")
    ap.add_argument("--watermark", help="透かしの文字")
    ap.add_argument("--ref", action="append", help="全ページに添える参照画像。何度でも")
    ap.add_argument("--style", help="スタイル（visual・standard・YAML。1 枚に凝縮するものは使えない）")
    ap.add_argument("--style-note", help="スタイルへの追加の注文")
    ap.add_argument("--image-look", choices=list(ST.IMAGE_LOOKS), help="絵の部分の画風")
    ap.add_argument("--layout", action="append", help="持ち込みのレイアウト（YAML）。何度でも")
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


def run(a, host) -> int:
    cfg = S.load_config()
    if a.resume:
        extra = [k for k in (*ARGS, "workspace", "deck", "open_slide_theme") if getattr(a, k, None)]
        if extra:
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
        ws.check_deck()
        record = {"id": run_id, "workspace": str(ws.root), "deck": ws.deck_id, "args": vars(args),
                  "theme": a.open_slide_theme, "fingerprint": mark, "added": []}
        run_dir.mkdir(parents=True)
        save_record(run_dir, record)
    else:
        if record["fingerprint"] != mark:
            raise Stop("台本・色・ロゴ・キャラの絵のどれかが、始めたときと変わっている。元に戻すか、残りのページを新しく実行する")
        ws = Workspace(record["workspace"], record["deck"])
    print(f"実行 ID: {run_id}", flush=True)

    fd = os.open(run_dir / "lock", os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600)
    try:
        if not OS.lock_nowait(fd):
            raise Stop("同じ実行が動いている", 1)
        return advance(a, host, pl, ws, run_dir, record, cfg)
    finally:
        os.close(fd)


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
        print(f"NG: デッキに足せなかった: {e}", file=sys.stderr)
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
    print("画面で同じデッキを開いているときは、再読み込みしてからノートを直す。書き出しは画面の Download メニューから")
