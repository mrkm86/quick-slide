"""資料のフォルダ（deck.json と pages/*.html）を読む（ADR 0001）。

deck.json:
    title（必須）・taste（同梱の名前かフォルダ。既定 quiet）・footer・page_numbers（既定 true）・watermark・
    logo・logo_white・logo_position（bottom-right 既定・bottom-left・top-right）・brand（色・ロゴ・字体。"#rrggbb"・YAML のパス・{primary, accent, …}。brands.py）・
    mode（描き方の既定。html 既定・image・motion）・draw（1 枚絵のページの {style, note, look}）・
    player（発表の部品の {notes, sound, guide, autoplay, dur, bgm, bgm_volume}。motion のページがある資料に効く。modes.py）・
    pages（[{id, file, title, talk, mode, draw, hidden, _memo, _ok, _wish, _characters}]）
- hidden: true のページは隠したページ。消さずに、出力とページ番号から外す。外すのはここ（load）だけで、`Deck.pages` は見えるページ（no は 1 から詰める）、
  隠したページは `Deck.hidden`（no は 0）。番号で呼べるのは見えるページだけ。`at` は deck.json の pages の中の位置（書き換えるときは no ではなくこれ）
- mode を省けば、どのスキルの入口から呼んでも html（同じ資料は同じ結果になる）。使わない方の file・draw は書いたまま残してよい（描き方を戻せる）
- パスは deck.json のあるフォルダから。資料のフォルダの外は、ロゴ・テイスト・キャラの絵だけ指せる（ページの中の参照は中だけ）
- 知らないキーは誤り（書き間違いに気づけるように）。`_` で始まるキーは見ない
- 1 ページの誤りで止めない。そのページは誤りの札にして、残りを描く。資料全体の誤りは DeckError（rc=2）
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from html import escape
from pathlib import Path

from . import modes as M

DEFAULT_TASTE = "quiet"
LOGO_POSITIONS = {"bottom-right": ["bottom-right", "bottom-left"], "bottom-left": ["bottom-left", "bottom-right"],
                  "top-right": ["top-right", "bottom-right"]}
DECK_KEYS = {"title", "taste", "footer", "page_numbers", "watermark", "logo", "logo_white", "logo_position", "brand", "mode", "draw", "player", "pages"}
PAGE_KEYS = {"id", "file", "title", "talk", "mode", "draw", "hidden"}
ID = re.compile(r"[a-z0-9](?:[a-z0-9_-]{0,62}[a-z0-9])?")


class DeckError(Exception):
    """資料全体の誤り（rc=2）。"""


@dataclass
class Page:
    no: int
    id: str
    title: str
    file: Path | None
    html: str
    talk: str = ""
    talks: list = field(default_factory=list)      # 段ごとの語り。0 番目が最初の画面、n 番目が n 番目に出る段（data-step の小さい順）
    staged: bool = False                           # talk を段ごとの配列で書いた
    memo: str = ""
    wish: str = ""
    ok: bool = False
    characters: object = None
    findings: list = field(default_factory=list)
    broken: bool = False
    mode: str = M.DEFAULT
    drawn: list = field(default_factory=list)      # 1 枚絵の中に描かせた文字
    draw: object = None                            # 1 枚絵のページの注文（中身は image_page が読む）
    at: int = 0                                    # deck.json の pages の中の位置（0 から）


@dataclass
class Deck:
    root: Path
    raw: dict
    title: str
    pages: list
    began: int = 0                                 # 読み始めた時刻（ns）。これより後に変わった元のファイルは、読んでいないかもしれない
    hidden: list = field(default_factory=list)     # 隠したページ


def bad(rule: str, target: str, detail: str, fix: str = "", level: str = "error") -> dict:
    return {"level": level, "rule": rule, "target": target, "detail": detail, "fix": fix}


def deck_file(path) -> Path:
    p = Path(path).expanduser().resolve()
    p = p / "deck.json" if p.is_dir() else p
    if not p.is_file():
        raise DeckError(f"deck.json が無い: {p}（`new` で雛形を作れる）")
    return p


def _placeholder(no: int, why: str) -> str:
    return (f'<section data-chrome="none"><h2>{no}枚目を描けない</h2><p>{escape(why)}</p></section>')


def _text(raw: dict, key: str, where: str) -> str:
    v = raw.get(key)
    if v is None:
        return ""
    if not isinstance(v, str):
        raise DeckError(f"{where}{key} は文字で書く（{type(v).__name__} が書いてある）")
    return v.strip()


def _talk(v) -> list:
    if v is None:
        return []
    if isinstance(v, str):
        return [v.strip()] if v.strip() else []
    if isinstance(v, list) and all(isinstance(x, str) for x in v):
        return [x.strip() for x in v]
    raise ValueError("talk は文字か、文字の配列（段ごと）で書く")


def pick(deck: Deck, page) -> Page:
    """id か番号（1 から）の、見えるページ。数で渡せば番号、文字なら id が先（id が「2」のページもありうる）。"""
    by = (lambda p: p.no == page), (lambda p: p.id == str(page)), (lambda p: str(p.no) == str(page))
    got = next((p for f in (by if isinstance(page, int) else by[1:]) for p in deck.pages if f(p)), None)
    if got is None:
        if any(p.id == str(page) for p in deck.hidden):
            raise DeckError(f"ページ「{page}」は隠してある。先に出す")
        raise DeckError(f"ページ「{page}」が無い（1〜{len(deck.pages)} か、{' / '.join(p.id for p in deck.pages)}）")
    return got


def pick_any(deck: Deck, page) -> Page:
    """隠したページも id で選べる pick（出す・動かす・外すのため）。"""
    return next((p for p in deck.hidden if p.id == str(page)), None) or pick(deck, page)


def load(path) -> Deck:
    began = time.time_ns()
    file = deck_file(path)
    root = file.parent
    try:
        raw = json.loads(file.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise DeckError(f"deck.json が読めない: {e}")
    if not isinstance(raw, dict):
        raise DeckError("deck.json は {title, pages, …} で書く")
    extra = sorted(k for k in raw if k not in DECK_KEYS and not k.startswith("_"))
    if extra:
        raise DeckError(f"deck.json に知らないキー: {', '.join(extra)}（使えるのは {'・'.join(sorted(DECK_KEYS))}）")
    title = _text(raw, "title", "deck.json の ")
    if not title:
        raise DeckError("deck.json に title が無い")
    for k in ("taste", "footer", "watermark", "logo", "logo_white", "logo_position"):
        _text(raw, k, "deck.json の ")
    if raw.get("logo_position") and raw["logo_position"] not in LOGO_POSITIONS:
        raise DeckError(f"logo_position は {' / '.join(LOGO_POSITIONS)} のどれか（{raw['logo_position']!r}）")
    if not isinstance(raw.get("page_numbers", True), bool):
        raise DeckError("page_numbers は true か false で書く")
    brand = raw.get("brand")
    if brand is not None and not isinstance(brand, (dict, str)):
        raise DeckError("brand は色（#rrggbb）・YAML のパス・{primary, accent, …} のどれかで書く")
    mode = raw.get("mode", M.DEFAULT)
    if mode not in M.MODES:
        raise DeckError(f"mode は {' / '.join(M.MODES)} のどれか（{mode!r}）")
    if raw.get("player") is not None:
        why = M.player_errors(raw["player"])
        if why:
            raise DeckError(f"deck.json の {why}")
        music = raw["player"].get("bgm")
        if music and not ((f := (root / music).resolve()).is_relative_to(root.resolve()) and f.is_file()):
            raise DeckError(f"deck.json の player の bgm が、資料のフォルダに無い: {music}")
    draw = raw.get("draw")
    if draw is not None and (not isinstance(draw, dict) or set(draw) - {"style", "note", "look"} or not all(isinstance(v, str) for v in draw.values())):
        raise DeckError("deck.json の draw は {style, note, look} を文字で書く（1 枚絵のページの作風）")
    specs = raw.get("pages")
    if not isinstance(specs, list) or not specs:
        raise DeckError("deck.json の pages は [{id, file, title}] の配列で書く（1 ページ以上）")
    pages, hidden, seen = [], [], set()
    for at, s in enumerate(specs):
        off = isinstance(s, dict) and s.get("hidden") is True
        p = _page(root, 0 if off else len(pages) + 1, s, seen, mode)
        p.at = at
        (hidden if off else pages).append(p)
    if not pages:
        raise DeckError("出すページが 1 つも無い（どれかの hidden を外す）")
    return Deck(root, raw, title, pages, began, hidden)


def _page(root: Path, no: int, s, seen: set, mode: str = M.DEFAULT) -> Page:
    p = Page(no, f"page-{no:02d}", "", None, "")
    errs = p.findings
    if not isinstance(s, dict):
        errs.append(bad("deck", f"{no}枚目", "ページは {id, file, title, …} で書く"))
        p.broken, p.html = True, _placeholder(no, "deck.json の書き方の誤り")
        seen.add(p.id)
        return p
    extra = sorted(k for k in s if k not in PAGE_KEYS and not k.startswith("_"))
    if extra:
        errs.append(bad("deck", f"{no}枚目", f"知らないキー: {', '.join(extra)}", f"使えるのは {'・'.join(sorted(PAGE_KEYS))} と _memo・_ok・_wish・_characters"))
    pid = s.get("id")
    if not isinstance(pid, str) or not ID.fullmatch(pid):
        errs.append(bad("deck", f"{no}枚目", f"id は英小文字・数字・ハイフンで書く（{pid!r}）", "例: 02-problem ではなく problem のような、並べ替えても変わらない名前にする"))
    elif pid in seen:
        errs.append(bad("deck", f"{no}枚目", f"id「{pid}」が 2 回出てくる", "ページごとに違う名前にする"))
    else:
        p.id = pid
    while p.id in seen:
        p.id += "-x"
    seen.add(p.id)
    if not isinstance(s.get("hidden", False), bool):
        errs.append(bad("deck", f"{no}枚目", "hidden は true か false で書く", "出すならキーごと外す"))
    title = s.get("title")
    if isinstance(title, str) and title.strip():
        p.title = title.strip()
    else:
        errs.append(bad("deck", f"{no}枚目", "title（このページの主張の 1 文）が無い", "目次・サムネイル・代替テキストに使うので書く"))
    try:
        p.talks = _talk(s.get("talk"))
        p.staged = isinstance(s.get("talk"), list)
        p.talk = "\n\n".join(x for x in p.talks if x)
    except ValueError as e:
        errs.append(bad("deck", f"{no}枚目", str(e)))
    for key, attr in (("_memo", "memo"), ("_wish", "wish")):
        v = s.get(key)
        if isinstance(v, str):
            setattr(p, attr, v.strip("\n") if v.strip() else "")
        elif key in s:
            errs.append(bad("deck", f"{no}枚目", f"{key} は文字で書く", "使わないならキーごと外す"))
    if isinstance(s.get("_ok"), bool):
        p.ok = s["_ok"]
    elif "_ok" in s:
        errs.append(bad("deck", f"{no}枚目", "_ok は true か false で書く", "使わないならキーごと外す"))
    p.characters = s.get("_characters")
    why = ""
    p.mode, p.draw = s.get("mode", mode), s.get("draw")
    if p.mode not in M.MODES:
        errs.append(bad("deck", f"{no}枚目", f"mode「{p.mode}」は無い", f"{' / '.join(M.MODES)} のどれかにする"))
        p.mode = M.DEFAULT
    name = s.get("file")
    if p.mode == "image":
        try:
            p.html, p.drawn = M.image().section(p, p.draw)
        except ValueError as e:
            errs.append(bad("draw", f"{no}枚目", str(e), "draw に {words: [描く文字], scene: 描く場面} を書く"))
            p.broken, p.html = True, _placeholder(no, str(e))
        return p
    if not isinstance(name, str) or not name.strip():
        why = "file（ページの HTML）が書いていない"
    else:
        f = (root / name).resolve()
        if not f.is_relative_to(root.resolve()):
            why = f"file が資料のフォルダの外を指している: {name}"
        elif not f.is_file():
            why = f"ページのファイルが無い: {name}"
        else:
            p.file = f
            try:
                p.html = f.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                why = f"UTF-8 で読めない: {name}"
            else:
                if not p.html.strip():
                    why = f"ページのファイルが空: {name}"
    if why:
        errs.append(bad("page-file", f"{no}枚目", why, "deck.json の file と、pages/ のファイル名を合わせる"))
        p.broken, p.html = True, _placeholder(no, why)
    return p
