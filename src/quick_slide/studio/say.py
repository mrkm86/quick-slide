"""言葉 → 直し。決まった言い方（画面のボタンの名前・辞書）はその場で決め、残りは書き手に「使える直し」の一覧で返させて、当てる前に確かめる。"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
from pathlib import Path

from . import prompts as P
from .engine import deckio, edit, layers, phrases

MAX_OPTIONS = 3
FORMATS = {"pdf": "pdf", "ピーディーエフ": "pdf", "pptx": "pptx", "パワポ": "pptx", "パワーポイント": "pptx", "powerpoint": "pptx", "画像": "png", "png": "png", "動画": "mp4", "mp4": "mp4"}
# 資料を開いているときに新しい 1 冊と読むのは、「〇〇の資料を作って」と直に言うか、「新しい・別の」があるときだけ（「資料の最後にまとめを作って」は直し）
NEW = re.compile(r"(?:資料|スライド|プレゼン|提案書|報告書)(?:を|も)?(?:\d+(?:ページ|枚)(?:くらい|ほど)?で?)?(?:新しく)?(?:作って|作りたい|つくって|つくりたい|作成して)|(?<!この)(?<!いまの)(?<!今の)(?:資料|スライド|プレゼン|提案書|報告書)を[^を]{1,40}(?:作って|つくって|作成して)(?:ください|下さい|ほしい|欲しい)?$|(?:新しい|別の)(?:資料|スライド|プレゼン|提案書|報告書)")
ORDER = re.compile(r"入れ替え|入れかえ|並べ替え|並べかえ|順番を|の(?:前|後ろ?|あと)に(?:移|動)|(?:1つ|1枚|1ページ)に(?:まとめ|して)")
ASK_ONLY = re.compile(r"案を|候補|どれがいい|選びたい|いくつか")
WHOLE = re.compile(r"作り直|書き直|組み直|やり直|レイアウト|別の見せ方")
FACT = re.compile(r"\s*(?:倍|割|点|%|％|円|ドル|億|万|千|年|か月|ヶ月|カ月|月|日|時|分(?![けか担])|秒|件|社|位|人|名)")
REMOVE = re.compile(r"(?:ページ|枚|頁)(?:目|と)*(?:を|は|も)?(?:全部|まるごと|丸ごと)?(?:消|外|削|減ら|いらない|要らない|なくして)|表紙(?:を|は)?(?:消|外|削|いらない)|(?:いらない|要らない|余分な|だぶった|重なった)(?:ページ|枚)|まとめて|(?:1枚|1ページ)に")
PICTURES = re.compile(r"書き出|出力|保存して|ダウンロード|(?:画像|png)で(?:欲しい|ほしい|ちょうだい|渡して|出して)")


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
    if fmt and (PICTURES.search(t) if fmt == "png" else re.search(r"書き出|出力|保存|ダウンロード|欲しい|ほしい|(?:pdf|pptx|パワポ|パワーポイント|動画|mp4)(?:に|で|を)?(?:して|出して|作って|ちょうだい|渡して)", t)):
        return {"kind": "export", "format": fmt}
    if re.fullmatch(r"(?:(?:まだ)?描いていない|残りの|足りない)?絵を(?:描いて|描く|全部描いて)", t):
        return {"kind": "fill", "pages": []}
    m = re.fullmatch(r"(\d)番(?:の?案)?(?:で|に|を|が(?:いい|良い|よい))?(?:する|して|お願い|選ぶ)?", t)
    if m:
        return {"kind": "pick", "no": int(m[1])}
    if re.fullmatch(r"それでも(?:元に)?(?:戻して|戻す)", t):
        return {"kind": "undo", "force": True}
    if phrases.undo_of_a_page(text):
        raise deckio.DeckError("戻せるのは、いちばん新しい直しから 1 つずつ。ページを選んで戻すことはできない。それでよければ「元に戻して」と頼む")
    op = phrases.as_op(text, deck, now)
    if op:
        return {"kind": op["do"]} | ({"no": op["no"]} if op["do"] == "pick" else {}) if op["do"] in ("undo", "pick") else {"kind": "op", "op": op}
    got = phrases.match(text, deck, now)
    it, pages = got["item"], got["pages"] or [now or deck.pages[0].id]
    if it and it["do"] == "redraw" and len(pages) == 1 and "data-gen" in deckio.pick(deck, pages[0]).html:
        return {"kind": "redraw", "page": pages[0], "note": text}
    if it and it["do"] in ("set", "undo", "pick", "remove"):         # 辞書では決まりきらなかった（ページを名指ししたテイストなど）
        it = it if it["do"] == "set" and not re.search(r"という|の文字|の言葉", t) else None
    layer = "image" if it and it["do"] == "mode" else it.get("layer") if it else None
    one = len(pages) == 1
    return {"kind": "write", "pages": pages, "named": bool(got["pages"]) and len(pages) < n, "layer": layer, "hint": phrases.describe(it) if it else "", "ask_only": bool(ASK_ONLY.search(text)) and one,
            "many": MAX_OPTIONS if one and (ASK_ONLY.search(text) or layer == "text") else 1, "order": bool(ORDER.search(t)), "whole": bool(WHOLE.search(t)), "remove": bool(REMOVE.search(t))}


def _allowed(op: dict, how: dict, mode: str) -> bool:
    """頼まれた層のほかに触る直しは断る（辞書が層を決めたときだけ）。"""
    do, layer = op.get("do"), how["layer"]
    if layer is None:
        return do != "remove" or how["remove"]
    if do == "mode":
        return layer == "image" and op.get("value") == "image" or layer == "motion" and op.get("value") == "motion"
    if mode == "image":                                  # 1 枚の絵は、描く文字と場面だけ
        return do == "words" and layer in ("text", "picture") or do == "page-set" and op.get("key") == "draw" or layer in ("figure", "motion") and do == "mode"
    if do == "words":
        return (op.get("layer") or "text") == layer
    if do == "page":
        return op.get("layer") == layer
    return do == "page-set" and layer == "motion" and op.get("key") == "talk"


def in_ask(text: str) -> set[str]:
    """頼みごとに書いてある数。枚数・ページの番号・案の番号は、資料に書く事実ではないので数えない。"""
    t = re.sub(r"\d+\s*(?:ページ|枚|頁|番)", "", _flat(text))
    return {m.replace(",", "") for m in re.findall(r"\d[\d,]*(?:\.\d+)?", t + " " + re.sub(r"[\d０-９]+\s*(?:ページ|枚|頁|番)", "", text))}


def known_numbers(deck, text: str) -> set[str]:
    out = in_ask(text)
    for p in deck.pages:
        out |= layers.numbers(p.html) | {m.replace(",", "") for m in re.findall(r"\d[\d,]*(?:\.\d+)?", " ".join([p.title, *p.talks, *p.drawn]))}
    return out


def new_numbers(texts: list[str], known: set[str]) -> list[str]:
    """もとに無い数字。1 けたは、数え上げ（「3 つ」「2 番」「1 冊」や、図の中の番号）として見逃す。量や時期を言う「5 倍」「3 割」「4 月」は見逃さない（「1 人」は数え上げ）。"""
    out = set()
    for t in texts:
        for m in re.finditer(r"\d[\d,]*(?:\.\d+)?", t):
            x = m[0].replace(",", "").rstrip(".")
            if x not in known and (len(x) > 1 or (f := FACT.match(t, m.end())) and not (x == "1" and f[0].strip() == "人")):
                out.add(x)
    return sorted(out)


def said(html: str) -> list[str]:
    """ページに書いてある文（図のラベルも）。"""
    return [i.text for i in layers.read(html).items]


def _texts(op: dict) -> list[str]:
    out = [str(op.get("to") or "")] if op.get("do") == "words" else []
    if isinstance(op.get("html"), str):
        out += said(op["html"])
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
        if page is None and op.get("do") in ("words", "page", "page-set", "mode", "move", "remove") and (len(target) < len(deck.pages) or op.get("do") != "mode"):
            raise ValueError(f"{op.get('do')} の page に、ページの番号が無い")
        if op.get("do") == "set" and how["named"]:
            raise ValueError("頼まれたのは名指しのページだけ。資料全体の設定（set）は変えない")
        if page and page.id not in target and not (how["order"] and op.get("do") in ("move", "remove")):
            raise ValueError(f"頼まれていない {page.no} ページ目を直そうとしている")
        if op.get("do") == "page" and op.get("layer") == "look":
            op |= {"layer": "text", "look": True}
        elif not (op.get("do") == "page" and op.get("layer") == "text"):      # 見た目だけの直しは、文字の層の差し替えにしか無い
            op.pop("look", None)
        if page:                                             # 番号でなく id で持つ（前の直しや、外の並べ替えで番号がずれても、同じページに当たる）
            op["page"] = page.id
        if op.get("do") == "add" and op.get("after") not in (None, "", 0, "0"):
            op["after"] = deckio.pick(deck, op["after"]).id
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


def _link(src: str, dst: str) -> None:
    try:
        os.link(src, dst)
    except OSError:                                          # 別のボリューム・権限が無い
        shutil.copy2(src, dst)


def dry(root: Path, ops: list[dict]) -> None:
    """写しの上で当ててみる（断られる直しは、案として見せない）。"""
    with tempfile.TemporaryDirectory(prefix="slide-dry-", ignore_cleanup_errors=True) as d:
        to = Path(d) / "deck"
        shutil.copytree(root, to, ignore=lambda base, names: [n for n in names if n.startswith(".") or (Path(base) == root and n in ("out", "assets"))])
        if (root / "assets").is_dir():                      # 曲・ロゴ・ブランドのファイルが要る。大きいことがあるので、写さずに同じ中身を指す
            shutil.copytree(root / "assets", to / "assets", copy_function=_link)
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
