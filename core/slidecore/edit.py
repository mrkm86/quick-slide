"""資料の直し（docs/adr/0041）。できることは下の一覧だけ。どれも、前の形を控えてから、当たるファイルだけを書き換える。

    words    {page, item, to, layer?}            テキストの 1 つを言い換える（layer は text か figure。省けば text）
    page     {page, layer, html, look?}          ページの HTML を替える。layer のほかが変わっていれば断る（whole なら何でもよい）
    set      {key, value}                        資料の設定を 1 つ替える（taste・brand・title・footer など。value が null なら外す）
    page-set {page, key, value}                  ページの設定を 1 つ替える（title・talk・draw・hidden。hidden は true で隠し、false か null で出す）
    mode     {page, value, draw?}                描き方を替える（html・image・motion。page が "all" なら全部）
    add      {id, title, html か draw, after?}   ページを足す
    move     {page, to か after}                 並べ替える。to は見える番号、after はそのページ（id か番号。0 なら先頭）のすぐ後ろ
    remove   {page}                              並びから外す（ページのファイルは残す）

- 控えは資料の `.slide/history/<番号>/`。`undo` で 1 つずつ戻る。直したあとに別の手で書き換わっていれば、消さずに断る
- 会話のエージェントと画面が同時に直しても混ざらないように、直す・戻すは資料ごとの錠の中でする（`alone`）
- 替えたあとの資料が読めなければ、元に戻して DeckError
- 絵の直し（revise）は imagegen。ここの `keep` に、描いた絵を控えさせる
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

from . import cache as K
from . import deckio as D
from . import layers as L
from . import modes as M
from . import oscompat as OS
from . import places as PL
from . import tastes as T

KEEP = 50                       # 控えの数。超えたら古いものから消す
SETTINGS = D.DECK_KEYS - {"pages", "mode"}
PAGE_SETTINGS = {"title", "talk", "draw", "hidden"}
WAIT = 60                       # ほかの直しが終わるのを待つ秒
_LOCK, _HELD = threading.RLock(), {}


class Outside(D.DeckError):
    """控えの戻し先が、資料とその絵の置き場の外。"""


@contextlib.contextmanager
def alone(root: Path):
    """この資料の直しと控えを、1 つずつにする（同じプロセスの中でも、別のプロセスとも）。中でもう一度呼んでもよい。"""
    key = str(root)
    with _LOCK:
        if key in _HELD:
            yield
            return
        PL.work(root).mkdir(parents=True, exist_ok=True)
        fd = os.open(PL.work(root) / "edit.lock", os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600)
        try:
            until = time.monotonic() + WAIT
            while not OS.lock_nowait(fd):
                if time.monotonic() > until:
                    raise D.DeckError("ほかの直しが終わらないので、当てなかった。少し待って、もう一度頼む")
                time.sleep(0.05)
            _HELD[key] = fd
            try:
                yield
                _trim(root)
            finally:
                del _HELD[key]
        finally:
            os.close(fd)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    OS.replace(tmp, path)


def _history(root: Path) -> Path:
    return PL.work(root) / "history"


def _entries(root: Path) -> list[Path]:
    h = _history(root)
    return sorted((p for p in h.iterdir() if p.is_dir() and re.fullmatch(r"\d{4,}", p.name)), key=lambda p: int(p.name)) if h.is_dir() else []


def _trim(root: Path) -> None:
    """古い控えを消す。まとめて当てている途中では消さない（全部戻せなくなる）。"""
    for p in _entries(root)[:-KEEP]:
        shutil.rmtree(p, ignore_errors=True)


def _mark(f: Path) -> str | None:
    return hashlib.sha256(f.read_bytes()).hexdigest()[:16] if f.is_file() else None


def mark(html: str) -> str:
    """ページの中身の印（考えている間に書き換わったかを見る）。"""
    return hashlib.sha256(html.encode("utf-8")).hexdigest()[:16]


def _note(d: Path) -> dict:
    return json.loads((d / "note.json").read_text(encoding="utf-8"))


def _save(d: Path, note: dict) -> None:
    _write(d / "note.json", json.dumps(note, ensure_ascii=False, indent=1) + "\n")


def _seal(root: Path, d: Path) -> None:
    """当てたあとの形の印を控えに足す。戻すときに違っていれば、そのあとに別の手が入っている。"""
    note = _note(d)
    for r in note["files"]:
        r["made"] = _mark(root / r["file"])
    _save(d, note)


def _target(root: Path, name: str) -> Path:
    """控えに書いてある戻し先。資料の中か、この資料の描いた絵の置き場だけ。受け取った資料の控えで、外のファイルに触らない。"""
    to = root / name
    pictures = K.area_path(K.root("slide", PL.load_config("slide")), root)
    if not any(to.resolve().is_relative_to(d.resolve()) for d in (root, pictures)):
        raise Outside(f"控えの戻し先が、資料の外を指している: {name}（絵の置き場の設定を変えたのなら、「それでも戻して」（undo --force）で、資料の中の分だけを戻せる）")
    return to


def keep(root: Path, was: dict[Path, bytes | None], say: str) -> None:
    """もう書き換えたファイル（資料の中でも外でも）の、前の中身を控える。長くかかる直し（絵）が、できあがってから呼ぶ。"""
    with alone(root):
        _seal(root, _keep(root, list(was), say, was))


def _keep(root: Path, files: list[Path], say: str, was: dict | None = None) -> Path:
    """files の今の形（was があれば、その中身）を控える。無いファイルは「無かった」と書く。"""
    old = _entries(root)
    to = _history(root) / f"{int(old[-1].name) + 1 if old else 1:04d}"
    d = to.with_name(f".{to.name}.new")            # 書き終えてから名前を付ける（読んでいる画面に、書きかけを見せない）
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    rows = []
    for i, f in enumerate(files):
        rel = f.relative_to(root).as_posix() if f.is_relative_to(root) else str(f)
        body = was[f] if was is not None else f.read_bytes() if f.is_file() else None
        rows.append({"file": rel, "kept": None if body is None else f"{i}{f.suffix}"})
        if body is not None:
            (d / f"{i}{f.suffix}").write_bytes(body)
    _save(d, {"id": uuid.uuid4().hex[:12], "say": say, "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "files": rows})
    OS.replace(d, to)
    return to


def _inside(root: Path, note: dict, skip: bool) -> list[tuple[dict, Path]]:
    rows = []
    for r in note["files"]:
        try:
            rows.append((r, _target(root, r["file"])))
        except Outside:
            if not skip:
                raise
    return rows


def _restore(root: Path, d: Path, skip: bool = False) -> dict:
    """控えの形に戻して、控えを消す。skip なら、資料の外を指すものには触らずに残りを戻す。"""
    note = _note(d)
    rows = _inside(root, note, skip)
    if any(r["kept"] and Path(r["kept"]).name != r["kept"] for r, _ in rows):
        raise D.DeckError("控えの書き方がおかしいので、戻さない")
    for r, to in rows:
        if r["kept"]:
            to.parent.mkdir(parents=True, exist_ok=True)
            tmp = to.with_name(to.name + ".tmp")
            shutil.copyfile(d / r["kept"], tmp)          # 時刻は今にする（変わったページとして描き直させる）
            OS.replace(tmp, to)
        else:
            to.unlink(missing_ok=True)
    gone = d.with_name(f".{d.name}.old")
    shutil.rmtree(gone, ignore_errors=True)
    OS.replace(d, gone)
    shutil.rmtree(gone, ignore_errors=True)
    return note


def undo(path, force: bool = False) -> str:
    """いちばん新しい直しを 1 つ戻す。戻した直しの言葉を返す。直したあとに別の手で書き換わっていれば、force でない限り断る。"""
    root = D.deck_file(path).parent
    with alone(root):
        got = _entries(root)
        if not got:
            raise D.DeckError("戻せる直しが無い")
        note = _note(got[-1])
        later = [Path(r["file"]).name if Path(r["file"]).is_absolute() else r["file"] for r, to in _inside(root, note, force) if "made" in r and _mark(to) != r["made"]]
        if later and not force:
            raise D.DeckError(f"「{note['say'][:60]}」のあとに、{'・'.join(later)} が別の手で書き換わっている。戻すとその分も消えるので、戻さなかった。それでもよければ「それでも戻して」（undo --force）")
        return _restore(root, got[-1], force)["say"]


def history(root: Path) -> list[dict]:
    """残っている直し（新しい順）。{say, at}。"""
    out = []
    for d in reversed(_entries(root)):
        with contextlib.suppress(OSError, ValueError, KeyError):
            note = _note(d)
            out.append({"say": note["say"], "at": note.get("at", "")})
    return out


def last(root: Path) -> str:
    """次の undo で戻る直しの言葉（無ければ空）。"""
    for _ in range(5):
        got = _entries(root)
        try:
            return _note(got[-1])["say"] if got else ""
        except FileNotFoundError:                  # 読む間に、別の人が戻した
            continue
    return ""


def _need(op: dict, *keys: str) -> None:
    lack = [k for k in keys if op.get(k) in (None, "")]
    if lack:
        raise D.DeckError(f"直し {op.get('do')} に {'・'.join(lack)} が無い")


def _heading(src: str) -> str:
    return next((i.text for i in L.read(src).items if i.tag in ("h1", "h2")), "")


def _same(a: str, b: str) -> bool:
    return re.sub(r"\s+", "", a) == re.sub(r"\s+", "", b)


def _placed(root: Path, page: str) -> list[Path]:
    """1 枚絵のページに置いてある絵（assets/gen/<ページ>-page.*）。描く注文が変われば外して、描き直させる。前の絵は控えに残り、undo で戻る。"""
    return sorted(f for f in (root / "assets" / "gen").glob(f"{page}-page.*") if f.is_file())


def _draw_of(deck: D.Deck, page: D.Page, given) -> dict:
    """1 枚絵にするときの注文。描く文字は、書いていなければページの見出し。"""
    have = next((s for s in deck.raw["pages"] if isinstance(s, dict) and s.get("id") == page.id), {}).get("draw") or {}
    draw = {**(have if isinstance(have, dict) else {}), **(given or {})}
    if "type" not in draw and not draw.get("words"):
        head = _heading(page.html)
        draw["words"] = [re.sub(r"(?<=[^\x00-\x7f]) (?=[^\x00-\x7f])", "", head) or page.title]        # 見出しの <br> は、つなげて読む
    if "type" not in draw and not str(draw.get("scene") or "").strip():
        raise D.DeckError(f"{page.no} ページ目を絵にするには、描く場面（draw の scene）が要る。例: {{\"scene\": \"朝の受付に、人が 1 人立っている\"}}")
    return draw


def apply(path, op: dict) -> dict:
    """直しを 1 つ当てる。{say: 1 行の文, pages: [変わったページの id], layers: [変わった層], deck: 設定が変わったか}。"""
    with alone(D.deck_file(path).parent):
        return _apply(path, op)


def _apply(path, op: dict) -> dict:
    file = D.deck_file(path)
    root = file.parent
    deck = D.load(file)
    raw = json.loads(file.read_text(encoding="utf-8"))
    do = op.get("do")
    specs = raw["pages"]
    writes: dict[Path, str] = {}
    moved: list[Path] = []                         # 注文が変わって、合わなくなる置いた絵
    hit, touched, settings = [], [], True

    def spec(p: D.Page) -> dict:
        s = specs[p.at]
        if not isinstance(s, dict):
            raise D.DeckError(f"{p.no} ページ目の deck.json の書き方を先に直す")
        return s

    def rename(p: D.Page, before: str, after: str) -> bool:
        """見出しと同じ題を付けていたら、題も合わせる。"""
        a, b = _heading(before), _heading(after)
        if a and b and a != b and _same(a, p.title):
            spec(p)["title"] = b
            return True
        return False

    if do == "words" and op.get("page") not in (None, "") and D.pick(deck, op["page"]).mode == "image":
        _need(op, "item", "to")                    # 絵の中の文字。注文の 1 つを替え、その 1 枚を描き直させる
        p = D.pick(deck, op["page"])
        words, to = M.image().words_list(p, spec(p).get("draw")), str(op["to"]).strip()
        if op.get("layer") not in (None, "text", "picture"):
            raise D.DeckError(f"{p.no} ページ目は 1 枚の絵なので、番号で呼べるのは絵の中のテキストだけ。図形の形や位置は、絵の直し（revise --note）で頼む")
        if words is None:
            raise D.DeckError(f"{p.no} ページ目の絵は型（draw の type）で書いてあるので、番号では直せない。draw の中の、そのテキストを書き換える")
        if str(op["item"]) not in {str(i) for i in range(1, len(words) + 1)}:
            raise D.DeckError(f"{p.no} ページ目の絵の中に {op['item']} 番のテキストは無い（1〜{len(words)} 番）")
        at = int(op["item"]) - 1
        was = words[at]
        if op.get("was") is not None and op["was"] != was:
            raise D.DeckError(f"{p.no} ページ目の絵の中の {op['item']} 番のテキストは、いまは「{was[:30]}」に変わっているので、当てなかった。見直して、もう一度頼む")
        if not to:
            raise D.DeckError("空のテキストにはできない。テキストを減らすなら、draw の words から外す")
        if to == was:
            raise D.DeckError(f"{p.no} ページ目は、前と何も変わっていない")
        s = spec(p)
        s["draw"] = {**(s.get("draw") or {}), "words": [*words[:at], to, *words[at + 1:]]}
        if at == 0 and _same(was, p.title):
            s["title"] = " ".join(to.split())
        moved = _placed(root, p.id)
        hit, touched, say = [p.id], ["picture"], f"{p.no} ページ目の絵の中の {op['item']} 番のテキストを「{' '.join(to.split())[:30]}」にした（この 1 枚は描き直しになる）"
    elif do in ("words", "page"):
        _need(op, "page")
        p = D.pick(deck, op["page"])
        if p.mode == "image" or p.file is None:
            raise D.DeckError(f"{p.no} ページ目は 1 枚の絵なので、HTML の差し替えはできない。テキストは番号（words）、場面は draw、図形や位置は絵の直し（revise）で直す" if p.mode == "image" else f"{p.no} ページ目のファイルを先に直す")
        if do == "words":
            _need(op, "item", "to")
            layer = op.get("layer") or "text"
            if layer not in ("text", "figure"):
                raise D.DeckError("言い換えられるのは、テキスト（text）と図形の中のテキスト（figure）")
            was = next((i for i in L.read(p.html).items if i.layer == layer and str(i.no) == str(op["item"])), None)
            if op.get("was") is not None and was and op["was"] not in (was.text, was.lines):
                raise D.DeckError(f"{p.no} ページ目の {op['item']} 番のテキストは、いまは「{was.text[:30]}」に変わっているので、当てなかった。見直して、もう一度頼む")
            try:
                new = L.words(p.html, layer, int(op["item"]), str(op["to"]))
            except (TypeError, ValueError) as e:
                raise D.DeckError(f"{p.no} ページ目: {e}")
            it = next(i for i in L.read(p.html).items if i.layer == layer and i.no == int(op["item"]))
            name = "見出し" if it.tag in ("h1", "h2") else f"{L.LAYERS[layer]}の {op['item']} 番"
            off = L.unmarked(p.html[it.start:it.end], new[it.start:len(new) - (len(p.html) - it.end)])
            what = f"{name}を「{' '.join(str(op['to']).split())[:30]}」にした" + (f"（強調していた「{'」「'.join(off)}」は、文から消えたので外れた）" if off else "")
        else:
            _need(op, "layer", "html")
            layer, new = op["layer"], op["html"]
            if layer != "whole" and layer not in L.LAYERS:
                raise D.DeckError(f"層は {' / '.join(f'{k}（{v}）' for k, v in L.LAYERS.items())} か whole（ページ全体）")
            if not isinstance(new, str) or "<section" not in new:
                raise D.DeckError("ページの HTML は、いちばん外を <section> にして渡す")
            bad = [] if layer == "whole" else L.broken(p.html, new, "look" if layer == "text" and op.get("look") else layer)
            if bad:
                raise D.DeckError(f"{'テキストの見た目' if op.get('look') else L.LAYERS[layer]}だけを直すはずが、{'・'.join(bad)}も変わっている（書き込まなかった）")
            what = f"{L.LAYERS[layer]}を直した" if layer != "whole" else "作り直した"
        diff = L.changed(p.html, new)
        if not diff:
            raise D.DeckError(f"{p.no} ページ目は、前と何も変わっていない")
        writes[p.file] = new
        settings = rename(p, p.html, new)
        hit, touched, say = [p.id], sorted(diff), f"{p.no} ページ目の{what}" if layer != "whole" else f"{p.no} ページ目を{what}"
    elif do == "set":
        _need(op, "key")
        k, v = op["key"], op.get("value")
        if k not in SETTINGS:
            raise D.DeckError(f"替えられる設定は {'・'.join(sorted(SETTINGS))}")
        if v is None:
            raw.pop(k, None)
        else:
            raw[k] = v
        name = {"taste": "テイスト", "brand": "ブランド", "title": "資料の題", "footer": "フッタ", "page_numbers": "ページ番号", "watermark": "透かし", "logo": "ロゴ"}.get(k, k)
        say = f"{name}を外した" if v is None else f"{name}を {v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)} にした"
        hit = [p.id for p in deck.pages]
    elif do == "page-set":
        _need(op, "page", "key")
        if op["key"] not in PAGE_SETTINGS:
            raise D.DeckError(f"ページで替えられる設定は {'・'.join(sorted(PAGE_SETTINGS))}")
        p = (D.pick_any if op["key"] == "hidden" else D.pick)(deck, op["page"])
        s, v = spec(p), op.get("value")
        if op["key"] == "hidden":
            if v not in (True, False, None):
                raise D.DeckError("hidden は true（非表示スライドにする）か false（表示する）")
            if v and p.no and len(deck.pages) == 1:
                raise D.DeckError("最後の 1 ページは非表示にできない")
            v = v or None
        if op["key"] == "draw":
            moved = _placed(root, p.id)
        if op["key"] == "draw" and isinstance(v, dict) and isinstance(s.get("draw"), dict):
            v = {**s["draw"], **v}                # 描く文字だけ・場面だけを替えられる
        if v is None:
            s.pop(op["key"], None)
        else:
            s[op["key"]] = v
        hit = [p.id]
        if op["key"] == "hidden":
            say = f"{p.no} ページ目「{p.title[:30]}」を非表示スライドに設定した" if v else f"非表示スライド「{p.title[:30]}」を表示に戻した"
        else:
            say = f"{p.no} ページ目の{ {'title': '題', 'talk': '話す台本', 'draw': '絵の注文'}[op['key']] }を替えた"
        touched = ["picture"] if op["key"] == "draw" else []
    elif do == "mode":
        _need(op, "page", "value")
        if op["value"] not in M.MODES:
            raise D.DeckError(f"描き方は {' / '.join(M.MODES)} のどれか（{op['value']!r}）")
        ps = deck.pages if op["page"] == "all" else [D.pick(deck, op["page"])]
        for p in ps:
            s = spec(p)
            if op["value"] == "image":
                moved += _placed(root, p.id) if op.get("draw") else []
                src = (root / s["file"]) if s.get("file") else None
                if not p.html or p.mode != "image" and src and src.is_file():
                    p.html = src.read_text(encoding="utf-8")
                s["draw"] = _draw_of(deck, p, op.get("draw"))
            elif not s.get("file"):
                raise D.DeckError(f"{p.no} ページ目は絵だけのページなので、{op['value']} にするには HTML が要る（page で whole を書く前に、add で足す）")
            s["mode"] = op["value"]
        name = {"html": "図解", "image": "1 枚の絵", "motion": "動きのあるページ"}[op["value"]]
        hit, say = [p.id for p in ps], ("全部のページ" if op["page"] == "all" else f"{ps[0].no} ページ目") + f"を{name}にした"
        touched = ["mode"]
    elif do == "add":
        _need(op, "id", "title")
        pid, after = str(op["id"]), len(specs) if op.get("after") is None else 0 if str(op["after"]) == "0" else D.pick_any(deck, op["after"]).at + 1
        if not D.ID.fullmatch(pid) or pid in {p.id for p in (*deck.pages, *deck.hidden)}:
            raise D.DeckError(f"新しいページの id が使えない: {pid}（英小文字・数字・ハイフンで、ほかと違う名前にする）")
        new = {"id": pid, "title": str(op["title"]).strip()}
        if op.get("html"):
            f = root / "pages" / f"{pid}.html"
            if f.exists():
                raise D.DeckError(f"pages/{pid}.html がもうある")
            writes[f] = op["html"]
            new["file"] = f"pages/{pid}.html"
        elif not op.get("draw"):
            raise D.DeckError("足すページの html か draw を渡す")
        if op.get("draw"):
            new["draw"] = op["draw"]
        mode = op.get("mode") or ("image" if op.get("draw") and not op.get("html") else None)
        if mode:
            new["mode"] = mode
        if op.get("talk"):
            new["talk"] = op["talk"]
        specs.insert(after, new)
        hit, say = [pid], f"{after + 1} ページ目に「{new['title'][:30]}」を足した"
    elif do == "move":
        _need(op, "page")
        p = D.pick_any(deck, op["page"])
        moving = specs.pop(p.at)
        if op.get("after") is not None:
            if str(op["after"]) == "0":
                specs.insert(0, moving)
            else:
                q = D.pick_any(deck, op["after"])
                if q.at == p.at:
                    raise D.DeckError("自分の後ろへは動かせない")
                specs.insert(q.at + (q.at < p.at), moving)
        else:
            _need(op, "to")
            try:
                to = int(op["to"])
            except (TypeError, ValueError):
                raise D.DeckError("行き先は番号で書く")
            if not 1 <= to <= len(deck.pages) or to == p.no:
                raise D.DeckError(f"行き先は 1〜{len(deck.pages)} の、今と違う番号")
            others = [q.at - (q.at > p.at) for q in deck.pages if q.at != p.at]      # 抜いたあとの、見えるページの位置
            specs.insert(others[to - 1] if to <= len(others) else others[-1] + 1, moving)
        no = sum(not (isinstance(s, dict) and s.get("hidden") is True) for s in specs[:specs.index(moving) + 1])
        hit = [p.id]
        say = f"{p.no} ページ目を {no} ページ目に動かした" if p.no else f"非表示スライド「{p.title[:30]}」を動かした"
    elif do == "remove":
        _need(op, "page")
        p = D.pick_any(deck, op["page"])
        if p.no and len(deck.pages) == 1:
            raise D.DeckError("最後の 1 ページは外せない")
        specs.pop(p.at)
        say = f"{p.no} ページ目「{p.title[:30]}」を外した" if p.no else f"非表示スライド「{p.title[:30]}」を外した"
    else:
        raise D.DeckError(f"知らない直し: {do!r}（使えるのは words・page・set・page-set・mode・add・move・remove）")

    if settings:
        writes[file] = json.dumps(raw, ensure_ascii=False, indent=2) + "\n"
        if raw == deck.raw and len(writes) == 1:
            raise D.DeckError("前と何も変わっていない")
        if do == "set" and op["key"] in ("taste", "brand"):       # 描けなくなる値は書かない
            T.load(raw.get("taste"), root, raw.get("brand"))
    kept = _keep(root, [*writes, *moved], say)
    try:
        for f in moved:
            f.unlink()
        for f, text in writes.items():
            _write(f, text)
        now = D.load(file)
        for p in (*now.pages, *now.hidden):                       # 直したページが読めなくなったら戻す（前からの誤りは、そのまま）
            if p.id in hit and p.broken and not any(q.id == p.id and q.broken for q in (*deck.pages, *deck.hidden)):
                raise D.DeckError(p.findings[-1]["detail"])
        _seal(root, kept)
    except BaseException:
        _restore(root, kept)
        raise
    return {"say": say, "pages": hit, "layers": touched, "deck": settings}


def count(root: Path) -> int:
    """いまの控えの番号（無ければ 0）。直しの前後で比べて、間に別の直しが入ったかを見る。"""
    got = _entries(root)
    return int(got[-1].name) if got else 0


def last_id(root: Path) -> str:
    """いちばん新しい控えの名前（番号は、戻すと使い回す。名前は同じにならない）。無ければ空。"""
    for _ in range(5):
        got = _entries(root)
        try:
            return str(_note(got[-1]).get("id") or got[-1].name) if got else ""
        except FileNotFoundError:
            continue
    return ""


def _join(root: Path, since: int, say: str = "") -> None:
    """since 番の控えに、それより後の控えをまとめる（undo 1 回で全部戻る）。"""
    kept = [d for d in _entries(root) if int(d.name) >= since]
    if len(kept) < 2:
        return
    first, notes = kept[0], [_note(d) for d in kept]
    rows, seen = [], {}
    for d, n in zip(kept, notes):
        for r in n["files"]:
            if r["file"] in seen:                        # 先の控えが、まとめる前の形。当てたあとの印は、後の控えのもの
                if "made" in r:
                    seen[r["file"]]["made"] = r["made"]
                continue
            if r["kept"] and d is not first:
                name = f"{d.name}-{r['kept']}"
                shutil.copy2(d / r["kept"], first / name)
                r = {**r, "kept": name}
            seen[r["file"]] = r
            rows.append(r)
    _save(first, {**notes[0], "say": say or "。".join(n["say"] for n in notes), "files": rows})
    for d in kept[1:]:
        shutil.rmtree(d)


def apply_all(path, ops: list[dict], say: str = "", *, seen: dict | None = None, onto: str = "") -> list[dict]:
    """直しをまとめて当て、控えを 1 つにする（undo 1 回で全部戻る）。1 つでも断られたら、どれも当てない。
    seen（ページの id → mark）を渡すと、直すページが考えたときと違っていれば断る。onto に控えの名前を渡すと、それがまだいちばん新しいときだけ、そこにまとめる。"""
    root = D.deck_file(path).parent
    with alone(root):
        if seen:
            now = {p.id: p for p in D.load(path).pages}
            for pid in {str(op["page"]) for op in ops if op.get("page") is not None} & set(seen):
                if pid not in now or mark(now[pid].html) != seen[pid]:
                    raise D.DeckError(f"考えている間に、{f'{now[pid].no} ページ目が書き換わった' if pid in now else f'ページ「{pid}」が無くなった'}ので、当てなかった。もう一度頼む")
        base, done = count(root), []
        since = base if onto and onto == last_id(root) else base + 1
        try:
            for op in ops:
                done.append(_apply(path, op))
        except BaseException:
            while count(root) > base:
                _restore(root, _entries(root)[-1])
            raise
        _join(root, since, say)
        return done


def listing(deck: D.Deck) -> list[dict]:
    """ページごとの、名前で呼べるもの。"""
    out = []
    for p in deck.pages:
        got = L.read(p.html) if p.mode != "image" and not p.broken else L.Page()
        rows = [{"layer": "picture", "no": i, "text": " ".join(w.split()), "lines": w, "head": i == 1} for i, w in enumerate(M.image().words_list(p, p.draw) or [], 1)] if p.mode == "image" else [{"layer": i.layer, "no": i.no, "text": i.text, "lines": i.lines, "head": i.tag in ("h1", "h2")} for i in got.items]
        have = [k for k in L.LAYERS if (k == "ground" and any(got.ground)) or (k != "ground" and getattr(got, k))]
        out.append({"no": p.no, "id": p.id, "title": p.title, "mode": p.mode, "layers": have if p.mode != "image" else ["picture"], "items": rows, "words": p.drawn, "talk": p.talks})
    return out
