"""言葉 → 直し。決まった言い方（画面のボタンの名前・辞書）はその場で決め、残りは書き手に「使える直し」の一覧で返させて、当てる前に確かめる。"""

from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path

from . import prompts as P
from .engine import deckio, edit, layers, phrases

MAX_OPTIONS = 3
FORMATS = {"pdf": "pdf", "ピーディーエフ": "pdf", "pptx": "pptx", "パワポ": "pptx", "パワーポイント": "pptx", "powerpoint": "pptx", "画像": "png", "png": "png"}
# 資料を開いているときに新しい 1 冊と読むのは、「〇〇の資料を作って」と直に言うか、「新しい・別の」があるときだけ（「資料の最後にまとめを作って」は直し）
NEW = re.compile(r"(?:資料|スライド|プレゼン|提案書|報告書)(?:を|も)?(?:\d+(?:ページ|枚)(?:くらい|ほど)?で?)?(?:新しく)?(?:作って|作りたい|つくって|つくりたい|作成して)|(?:新しい|別の)(?:資料|スライド|プレゼン|提案書|報告書)")
ORDER = re.compile(r"入れ替え|入れかえ|並べ替え|並べかえ|順番を|の(?:前|後ろ?|あと)に(?:移|動)|(?:1つ|1枚|1ページ)に(?:まとめ|して)")
ASK_ONLY = re.compile(r"案を|候補|どれがいい|選びたい|いくつか")
WHOLE = re.compile(r"作り直|書き直|組み直|やり直|レイアウト|別の見せ方")
REMOVE = re.compile(r"消|外し|削|いらない|要らない|なくして|まとめて")


def _flat(t: str) -> str:
    return phrases._digits(phrases._flat(t))


def read(text: str, deck, now: str | None) -> dict:
    """{kind: new・go・export・fill・stop・undo・pick・op・redraw・write, …}。deck が無ければ new。"""
    t = _flat(text)
    if t in ("止めて", "とめて", "止める", "やめて", "中止"):
        return {"kind": "stop"}
    if deck is None or NEW.search(t):
        return {"kind": "new"}
    n = len(deck.pages)
    at = deckio.pick(deck, now).no if now else 1
    m = re.fullmatch(r"(?:(\d+)(?:ページ目?|枚目|番目)?|(次|前|最初|最後)(?:のページ)?|(表紙))(?:を|に|へ)?(?:見せて|見せる|開いて|開く|出して|行って|移って|移動して|進んで|進む|戻って|戻る)?", t)
    if m and not (m[1] and t.isdigit() and int(t) > n):
        no = int(m[1]) if m[1] else 1 if m[3] else {"次": at + 1, "前": at - 1, "最初": 1, "最後": n}[m[2]]
        if not 1 <= no <= n:
            raise deckio.DeckError(f"{no} ページ目は無い（全部で {n} ページ）" if 0 < no and m[1] else "これより先のページは無い" if no > n else "これより前のページは無い")
        return {"kind": "go", "page": deck.pages[no - 1].id}
    fmt = next((v for k, v in FORMATS.items() if k in t), None)
    if fmt and re.search(r"書き出|出力|保存|ダウンロード|欲しい|ほしい|(?:pdf|pptx|パワポ|パワーポイント)(?:に|で|を)?(?:して|出して|作って|ちょうだい|渡して)", t):
        return {"kind": "export", "format": fmt}
    if re.fullmatch(r"(?:(?:まだ)?描いていない|残りの|足りない)?絵を(?:描いて|描く|全部描いて)", t):
        return {"kind": "fill", "pages": []}
    m = re.fullmatch(r"(\d)番(?:の?案)?(?:で|に|を|が(?:いい|良い|よい))?(?:する|して|お願い|選ぶ)?", t)
    if m:
        return {"kind": "pick", "no": int(m[1])}
    op = phrases.as_op(text, deck, now)
    if op:
        return {"kind": op["do"]} | ({"no": op["no"]} if op["do"] == "pick" else {}) if op["do"] in ("undo", "pick") else {"kind": "op", "op": op}
    got = phrases.match(text, deck, now)
    it, pages = got["item"], got["pages"] or [now or deck.pages[0].id]
    if it and it["do"] == "redraw" and len(pages) == 1 and "data-gen" in deckio.pick(deck, pages[0]).html:
        return {"kind": "redraw", "page": pages[0], "note": text}
    if it and it["do"] in ("set", "undo", "pick", "remove"):         # 辞書では決まりきらなかった（ページを名指ししたテイストなど）
        it = None if it["do"] != "set" else it
    layer = "image" if it and it["do"] == "mode" else it.get("layer") if it else None
    one = len(pages) == 1
    return {"kind": "write", "pages": pages, "layer": layer, "hint": phrases.describe(it) if it else "", "ask_only": bool(ASK_ONLY.search(text)) and one,
            "many": MAX_OPTIONS if one and (ASK_ONLY.search(text) or layer == "text") else 1, "order": bool(ORDER.search(t)), "whole": bool(WHOLE.search(t)), "remove": bool(REMOVE.search(t))}


def _allowed(op: dict, how: dict, mode: str) -> bool:
    """頼まれた層のほかに触る直しは断る（辞書が層を決めたときだけ）。"""
    do, layer = op.get("do"), how["layer"]
    if layer is None:
        return do != "remove" or how["remove"]
    if do == "mode":
        return layer == "image" and op.get("value") == "image" or layer == "motion" and op.get("value") == "motion"
    if mode == "image":                                  # 1 枚の絵は、描く文字と場面だけ
        return do == "page-set" and op.get("key") == "draw" or layer in ("figure", "motion") and do == "mode"
    if do == "words":
        return (op.get("layer") or "text") == layer
    if do == "page":
        return op.get("layer") == layer
    return do == "page-set" and layer == "motion" and op.get("key") == "talk"


def known_numbers(deck, text: str) -> set[str]:
    out = {m.replace(",", "") for m in re.findall(r"\d[\d,]*(?:\.\d+)?", _flat(text) + " " + text)}
    for p in deck.pages:
        out |= layers.numbers(p.html) | {m.replace(",", "") for m in re.findall(r"\d[\d,]*(?:\.\d+)?", " ".join([p.title, *p.talks, *p.drawn]))}
    return out


def new_numbers(texts: list[str], known: set[str]) -> list[str]:
    """もとに無い数字。1 けたの整数（「3 つ」など、数えた数）は見逃す。"""
    got = {m.replace(",", "") for t in texts for m in re.findall(r"\d[\d,]*(?:\.\d+)?", t)}
    return sorted(x for x in got - known if not re.fullmatch(r"\d", x))


def _texts(op: dict) -> list[str]:
    out = [str(op.get("to") or "")] if op.get("do") == "words" else []
    if isinstance(op.get("html"), str):
        out += layers.numbers(op["html"])
    if op.get("do") in ("page-set", "set", "add") and op.get("key") not in ("brand", "taste"):
        out += [str(op.get("value") or ""), str(op.get("title") or "")]
    draw = op.get("draw")
    return out + ([str(w) for w in draw.get("words") or []] if isinstance(draw, dict) else [])


def check(deck, option: dict, how: dict, text: str) -> list[dict]:
    """書き手の 1 案を確かめて、当てられる直しの並びにする。だめなら ValueError（理由は書き手に返す）。"""
    ops = option.get("ops") if isinstance(option, dict) else None
    if not isinstance(ops, list) or not ops or not all(isinstance(o, dict) for o in ops):
        raise ValueError("ops（直しの並び）が無い")
    target = {deckio.pick(deck, x).id for x in how["pages"]}
    known, out = known_numbers(deck, text), []
    for op in ops:
        op = dict(op)
        page = deckio.pick(deck, op["page"]) if op.get("page") not in (None, "", "all") else None
        if page and page.id not in target and op.get("do") not in ("move", "remove"):
            raise ValueError(f"頼まれていない {page.no} ページ目を直そうとしている")
        if op.get("do") == "page" and op.get("layer") == "look":
            op |= {"layer": "text", "look": True}
        if op.get("do") == "page" and op.get("layer") == "whole" and not how["whole"]:
            raise ValueError("ページ全体の差し替えは、作り直しを頼まれたときだけ。直す層を 1 つ選ぶ")
        if not _allowed({**op, "layer": "look"} if op.get("look") else op, how, page.mode if page else ""):
            raise ValueError(f"頼まれたのは「{how['hint'] or text}」だけ。{op.get('do')}（{op.get('layer') or op.get('value') or ''}）はその外の直し")
        more = new_numbers(_texts(op), known)
        if more:
            raise ValueError(f"もとに無い数字がある: {'・'.join(more)}")
        out.append(op)
    dry(deck.root, out)
    return out


def dry(root: Path, ops: list[dict]) -> None:
    """写しの上で当ててみる（断られる直しは、案として見せない）。"""
    with tempfile.TemporaryDirectory(prefix="slide-dry-", ignore_cleanup_errors=True) as d:
        to = Path(d) / "deck"
        shutil.copytree(root, to, ignore=lambda base, names: [n for n in names if n.startswith(".") or (Path(base) == root and n in ("out", "assets"))])
        try:
            edit.apply_all(to, ops)
        except deckio.DeckError as e:
            raise ValueError(str(e)) from None


def options(ask, deck, how: dict, text: str) -> list[dict]:
    """書き手に案を出させる。[{title, ops}]。通る案が 1 つも無ければ、理由を添えてもう 1 度だけ頼む。"""
    back = ""
    for _ in range(2):
        got = ask(P.edit(deck, [deckio.pick(deck, x) for x in how["pages"]], text, how["hint"], how["many"], back))
        if got.get("cannot"):
            raise deckio.DeckError(str(got["cannot"])[:200])
        good, bad = [], []
        for o in (got.get("options") if isinstance(got.get("options"), list) else [])[:MAX_OPTIONS]:
            try:
                good.append({"title": str(o.get("title") or "")[:60] if isinstance(o, dict) else "", "ops": check(deck, o, how, text)})
            except (ValueError, TypeError, deckio.DeckError) as e:
                bad.append(str(e))
        if good:
            return good
        back = "\n".join(f"- {b}" for b in bad) or "- options が空"
    raise deckio.DeckError(f"直せなかった（{(bad or ['案が返らなかった'])[0][:160]}）。言い方を変えて、もう一度頼む")


def sentence(no: int, f: dict) -> str:
    """検査の結果を、読み上げられる 1 文にする。"""
    target = f.get("target") or ""
    words = re.search(r"「.*」", target)
    head = re.search(r"\bh[12]\b", target.rsplit(">", 1)[-1])
    what = ("見出し" if head else "") + (words[0] if words else "")
    return f"{no} ページ目" + (f"の{what}" if what else "") + f": {f['detail']}"
