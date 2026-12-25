"""言い方の辞書: 口頭の言い方を「どのページの・どの層を・どうするか」に読み替える対応表（docs/adr/0041）。

置き方と読む口は組み見本と同じ: 同梱は core/dictionary/phrases.json、外のものは設定の `dictionary` に書いた .json（どちらも {items: […]}。say のある項目が言い方）。
使った言い方は `add` で足せる。足す先は資料の `.slide/phrases.json`（その資料だけ）か、データの置き場の `phrases.json`（どの資料でも）。後から足したものが先に当たる。

    {id, title: 言い方の例, say: [当たる言葉。* は間に何か挟まってよい], do, layer?, key?, value?, target?, how?}

do は直しの種類:
    set・mode・undo・pick・remove   辞書だけで決まる（mode の image は、描く場面 scene を考えて添える）
    rewrite                         ページの HTML を書き直す。layer のほかは変えない（look は文字の見た目）。how が書き方
    redraw                          描いた絵を直す（revise）。言われた言葉をそのまま渡す

ここは表を引くだけ。表に無い言い方の読み取りは、会話しているエージェントか、画面の書き手がする。
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

from . import deckio as D
from . import edit as E
from . import oscompat as OS
from . import places as PL

BUNDLED = Path(__file__).resolve().parents[1] / "dictionary" / "phrases.json"
DO = ("set", "mode", "undo", "pick", "remove", "rewrite", "redraw")
KEYS = {"id", "title", "say", "do", "layer", "key", "value", "target", "how"}
LAYERS = ("text", "look", "figure", "picture", "ground", "motion")
KANJI = "〇一二三四五六七八九"


def _read(f: Path, notes: list[str]) -> list[dict]:
    try:
        raw = json.loads(f.read_text(encoding="utf-8"))
        items = raw.get("items") if isinstance(raw, dict) else None
        out = []
        for it in items if isinstance(items, list) else []:
            if not isinstance(it, dict) or "say" not in it:
                continue
            why = wrong(it)
            if why:
                notes.append(f"言い方を読めない: {f.name} の「{it.get('title') or it.get('id')}」（{why}）")
            else:
                out.append({**it, "file": str(f)})
        return out
    except (OSError, ValueError) as e:
        notes.append(f"言い方の辞書を読めない: {f}（{str(e)[:80]}）")
        return []


def wrong(it: dict) -> str:
    say = it.get("say")
    if not isinstance(it.get("title"), str) or not isinstance(say, list) or not say or not all(isinstance(x, str) and len(_flat(x).strip("*")) >= 2 for x in say):
        return "title と、2 文字以上の say の並びが要る"
    if it.get("do") not in DO:
        return f"do は {'・'.join(DO)} のどれか"
    if it["do"] in ("rewrite", "redraw") and it.get("layer") not in LAYERS:
        return f"layer は {'・'.join(LAYERS)} のどれか"
    if it["do"] == "rewrite" and not it.get("how"):
        return "rewrite には how（どう直すか）が要る"
    if it["do"] in ("set", "mode") and not it.get("value"):
        return "value が要る"
    return f"知らないキー: {', '.join(sorted(set(it) - KEYS - {'file'}))}" if set(it) - KEYS - {"file"} else ""


def load(root: Path | None = None) -> tuple[list[dict], list[str]]:
    """(言い方の並び, 読めなかったこと)。資料のもの → データの置き場のもの → 設定の dictionary → 同梱、の順。"""
    notes: list[str] = []
    own = [*([PL.work(root) / "phrases.json"] if root else []), PL.home() / "phrases.json"]
    files = [f for f in own if f.is_file()]
    places = PL.load_config("slide").get("dictionary") or []
    for x in [places] if isinstance(places, str) else places:
        p = Path(str(x)).expanduser()
        files += [p] if p.suffix == ".json" and p.is_file() else sorted(p.glob("*.json")) if p.is_dir() else []
    out = []
    for f in [*files, BUNDLED]:
        got = _read(f, notes)
        out += reversed(got) if f in own else got
    return out, notes


def add(item: dict, root: Path | None) -> Path:
    """使った言い方を足す。root があればその資料だけ、無ければどの資料でも。"""
    item = {k: v for k, v in item.items() if v not in (None, "", [])}
    why = wrong(item)
    if why:
        raise D.DeckError(why)
    f = PL.work(root) / "phrases.json" if root else PL.home() / "phrases.json"
    raw = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {"title": "使った言い方", "items": []}
    raw["items"] = [x for x in raw["items"] if x.get("title") != item["title"]] + [{"id": f"used-{len(raw['items']) + 1}", **item}]
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(raw, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    OS.replace(tmp, f)
    return f


def _flat(t: str) -> str:
    return re.sub(r"[\s、。，．,.!！?？「」『』]+", "", unicodedata.normalize("NFKC", t)).lower()


def _hit(say: str, text: str) -> int:
    """当たった長さ（当たらなければ 0）。"""
    parts = [re.escape(x) for x in _flat(say).split("*") if x]
    m = re.search(".{0,12}?".join(parts), text)
    return sum(len(x) for x in _flat(say).split("*")) if m else 0


def _digits(t: str) -> str:
    """漢数字（九十九まで）を数字に。「一覧」「一番」のような語を壊さないよう、数の単位が続くときだけ。"""
    def one(m):
        a, ten, b = re.match(rf"([{KANJI}]?)(十?)([{KANJI}]?)$", m[1]).groups()
        return str((KANJI.index(a) if a else 1) * 10 + (KANJI.index(b) if b else 0) if ten else KANJI.index(a or b)) + m[2]
    num = rf"(?:[{KANJI}]?十[{KANJI}]?|[{KANJI}])"
    t = re.sub(rf"({num})(ページ|枚|番|頁)", one, t)
    for _ in range(3):                                   # 「二から四ページ」「二と三と四枚目」: 後ろから数字になっていく
        t = re.sub(rf"({num})((?:から|と|や|・|〜|~)(?=\d+(?:ページ|枚|頁|と|や|・)))", one, t)
    return t


# 戻す・外す・案を選ぶ・資料の設定は、頼みがそれだけのときに限る。「3 ページ目の図を消して」「見出しの色を元に戻して」のように、
# 当たった言葉とページの名指しとつなぎのほかに言葉が残れば、別の頼み（書き手が読む）
_WHERE = re.compile(r"(?:\d+(?:(?:ページ|枚|頁)目?)?(?:から|と|・|や|〜|~|-))*\d+(?:ページ|枚|頁|番)目?|表紙|最後の?(?:ページ|枚)?|(?:いま|今)の|この|その|全体|全部|ぜんぶ|すべて|全て|全ページ|資料|スライド|ページ|枚目")
_LINK = re.compile(r"もう少し|もうちょっと|もっと|出して|\d+|目|少し|ちょっと|やっぱり|やはり|さっき|ひとつ|一つ|1つ|直し|変更|まるごと|丸ごと|いちど|一度|感じ|雰囲気|テイスト|調子|向け|ふう|風|っぽく|らしく|ください|下さい|お願い|おねがい|ほしい|欲しい|なって|しよう|にして|として|して|した|する|します|てみて|みて|案|[をにはのでがもへとてたなくいねよ]")


def _whole(it: dict, text: str) -> bool:
    """頼みが、この言い方だけでできているか。"""
    t = _digits(text)
    for say in sorted(it["say"], key=lambda s: -len(s)):
        m = re.search(".{0,12}?".join(re.escape(x) for x in _flat(say).split("*") if x), t)
        if m and not _LINK.sub("", _WHERE.sub("", t[:m.start()] + "|" + "".join(_between(say, m[0])) + "|" + t[m.end():])).strip("|"):
            return True
    return False


_PAGE = re.compile(r"\d+(?:ページ|枚|頁)|表紙|最後の(?:ページ|枚)|最後(?:を|は|も)?(?=元に|戻|取り消)|(?:この|その|今の|いまの)(?:ページ|枚|頁)")


def undo_of_a_page(text: str) -> bool:
    """「3 ページ目の直しを戻して」。控えは新しい順にしか戻せないので、いちばん新しい直しを黙って戻さない。"""
    t = _flat(text)
    return bool(_PAGE.search(_digits(t))) and any(it["do"] == "undo" and any(_hit(s, t) for s in it["say"]) and _whole(it, t) for it in load()[0])


def _between(say: str, got: str) -> list[str]:
    """「ページ*消し」の * に挟まった言葉。"""
    m = re.fullmatch("(.*?)".join(re.escape(x) for x in _flat(say).split("*") if x), got)
    return list(m.groups()) if m else []


def number(text: str) -> int | None:
    """「2 番で」の番号。"""
    m = re.search(r"(\d+)番", _digits(_flat(text)))
    return int(m[1]) if m else None


def where(text: str, deck: D.Deck, now: str | None = None) -> list[str] | None:
    """言葉の指すページの id の並び。全体なら全部。言っていなければ None。now は、いま見ているページ（「この」）。"""
    t = _digits(_flat(text))
    n = len(deck.pages)
    ids = [p.id for p in deck.pages]
    unit = r"(?:ページ|枚|頁)"
    t = re.sub(r"1枚(?=の?絵)", "", re.sub(rf"(この|その)1{unit}", r"\1", t))      # 「この 1 枚」「1 枚絵」は番号ではない
    got: list[int] = []
    for m in re.finditer(rf"(\d+)(?:{unit}目?)?(?:から|〜|~|-)(\d+){unit}", t):
        got += range(int(m[1]), int(m[2]) + 1)
    for m in re.finditer(rf"((?:\d+(?:{unit}目?)?(?:と|・|や))*\d+){unit}", t):
        got += [int(x) for x in re.findall(r"\d+", m[1])]
    if "表紙" in t:
        got.append(1)
    if re.search(rf"最後の{unit}?|おしまい|締めのページ", t):
        got.append(n)
    bad = [x for x in got if not 1 <= x <= n]
    if bad:
        raise D.DeckError(f"{bad[0]} ページ目は無い（全部で {n} ページ）")
    if got:
        return [ids[i - 1] for i in sorted(set(got))]
    if re.search(rf"全体|全部|ぜんぶ|すべて|全て|全{unit}|どの{unit}も|資料を", t):
        return ids
    if now and re.search(rf"この|ここ|いまの|今の", t):
        return [D.pick(deck, now).id]
    return None


def match(text: str, deck: D.Deck | None = None, now: str | None = None) -> dict:
    """{pages, item, others}。item はいちばん長く当たった言い方（無ければ None）。同じ長さなら、先に読んだ方。"""
    items, _ = load(deck.root if deck else None)
    t = _flat(text)
    scored = [(max(_hit(s, t) for s in it["say"]), -i, it) for i, it in enumerate(items)]
    hits = [it for n, _, it in sorted((x for x in scored if x[0]), key=lambda x: x[:2], reverse=True)]
    hits = [it for it in hits if it["do"] not in ("undo", "remove", "pick") or _whole(it, t) and not (it["do"] == "undo" and _PAGE.search(_digits(t)))]
    return {"pages": where(text, deck, now) if deck else None, "item": hits[0] if hits else None, "others": [h["title"] for h in hits[1:4]]}


def as_op(text: str, deck: D.Deck, now: str | None = None) -> dict | None:
    """辞書だけで決まる直しなら、その直し（edit.apply に渡す形。undo・pick も）。考える所が残るなら None。"""
    got = match(text, deck, now)
    it, pages = got["item"], got["pages"]
    if it is None:
        return None
    if it["do"] == "undo":
        return {"do": "undo"}
    if it["do"] == "pick":
        n = number(text)
        return {"do": "pick", "no": n} if n else None
    if it["do"] == "set" and _whole(it, _flat(text)) and (pages is None or len(pages) == len(deck.pages)):       # テイストは資料全体のもの
        return {"do": "set", "key": it.get("key") or "taste", "value": it["value"]}
    if it["do"] == "remove" and pages and len(pages) == 1:
        return {"do": "remove", "page": pages[0]}
    if it["do"] == "mode" and it["value"] != "image" and pages:
        return {"do": "mode", "page": "all" if len(pages) == len(deck.pages) else pages[0], "value": it["value"]} if len(pages) in (1, len(deck.pages)) else None
    return None


def describe(it: dict) -> str:
    what = {"set": f"{it.get('key')} を {it.get('value')} に", "mode": f"ページを {it.get('value')} に", "undo": "1 つ戻す", "pick": "案を選ぶ", "remove": "ページを外す",
            "rewrite": f"{ {**E.L.LAYERS, 'look': '文字の見た目'}.get(it.get('layer'), '')}を書き直す", "redraw": "絵を直す"}[it["do"]]
    return f"「{it['title']}」→ {what}" + (f"。{it['how']}" if it.get("how") else "")


