"""言葉 → 直し。画面の操作（開く・書き出す・戻す・案の番号）とページの指し方だけをここで読み、どの層をどう直すかは、書き手に「使える直し」の一覧で返させて、当てる前に確かめる。"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
import unicodedata
from pathlib import Path

from . import prompts as P
from .engine import deckio, edit, layers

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


KANJI = "〇一二三四五六七八九"
UNDO = r"(?:元に戻し?て|元に戻す|戻して|取り消して|取り消す|(?:さっき|前)のに戻して|やっぱりやめて)"
LEAD = r"(?:やっぱり|やはり|いまの|今の|さっきの|最後の|直し|変更|を|は|も|1つ|一つ|ひとつ)*"           # 「最後の直しを元に戻して」
A_PAGE = r"(?:\d+(?:ページ|枚|頁)目?|表紙|最後(?:の?(?:ページ|枚))?|(?:この|その|今の|いまの)(?:ページ|枚|頁))"


def _plain(t: str) -> str:
    return re.sub(r"[\s、。，．,.!！?？「」『』]+", "", unicodedata.normalize("NFKC", t)).lower()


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


def _flat(t: str) -> str:
    return _digits(_plain(t))


def where(text: str, deck, now: str | None = None) -> list[str] | None:
    """言葉の指すページの id の並び。全体なら全部。言っていなければ None。now は、いま見ているページ（「この」）。"""
    t = _flat(text)
    n = len(deck.pages)
    ids = [p.id for p in deck.pages]
    unit = r"(?:ページ|枚|頁)"
    t = re.sub(r"1枚(?=の?(?:絵|画像))", "", re.sub(rf"(この|その)1{unit}", r"\1", t))      # 「この 1 枚」「1 枚絵」は番号ではない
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
        raise deckio.DeckError(f"{bad[0]} ページ目は無い（全部で {n} ページ）")
    if got:
        return [ids[i - 1] for i in sorted(set(got))]
    if re.search(rf"全体|全部|ぜんぶ|すべて|全て|全{unit}|どの{unit}も|資料を", t):
        return ids
    if now and re.search("この|ここ|いまの|今の", t):
        return [deckio.pick(deck, now).id]
    return None


def read(text: str, deck, now: str | None) -> dict:
    """{kind: new・go・export・fill・stop・undo・pick・write, …}。deck が無ければ new。"""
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
    if re.fullmatch(LEAD + UNDO, t):
        return {"kind": "undo"}
    if re.fullmatch(rf"{A_PAGE}(?:だけ)?(?:の|を|は|も)?{LEAD}{UNDO}", t):       # 控えは新しい順にしか戻せない。いちばん新しい直しを黙って戻さない
        raise deckio.DeckError("戻せるのは、いちばん新しい直しから 1 つずつ。ページを選んで戻すことはできない。それでよければ「元に戻して」と頼む")
    said = where(text, deck, now)
    pages = said or [now or deck.pages[0].id]
    return {"kind": "write", "pages": pages, "named": bool(said) and len(pages) < n, "ask_only": bool(ASK_ONLY.search(text)) and len(pages) == 1,
            "many": MAX_OPTIONS if len(pages) == 1 else 1, "order": bool(ORDER.search(t)), "whole": bool(WHOLE.search(t)), "remove": bool(REMOVE.search(t))}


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
        elif not (op.get("do") == "page" and op.get("layer") == "text"):      # 見た目だけの直しは、テキストの層の差し替えにしか無い
            op.pop("look", None)
        if page:                                             # 番号でなく id で持つ（前の直しや、外の並べ替えで番号がずれても、同じページに当たる）
            op["page"] = page.id
        if op.get("do") == "add" and op.get("after") not in (None, "", 0, "0"):
            op["after"] = deckio.pick(deck, op["after"]).id
        if op.get("do") == "page" and op.get("layer") == "whole" and not how["whole"]:
            raise ValueError("ページ全体の差し替えは、作り直しを頼まれたときだけ。直す層を 1 つ選ぶ")
        if op.get("do") == "remove" and not how["remove"]:
            raise ValueError("ページを外すことは頼まれていない")
        if op.get("do") == "redraw":                         # 絵の描き手に渡す。写しには当てられない
            if len(ops) > 1 or page is None or "data-gen" not in page.html:
                raise ValueError("redraw は、描いた絵のあるページに、1 つだけで使う")
            return [{"do": "redraw", "page": page.id, "note": str(op.get("note") or text)}]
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
        got = ask(P.edit(deck, [deckio.pick(deck, x) for x in how["pages"]], text, how["many"], how["ask_only"], back))
        if got.get("cannot"):
            raise deckio.DeckError(str(got["cannot"])[:200])
        good, bad = [], []
        for o in (got.get("options") if isinstance(got.get("options"), list) else [])[:MAX_OPTIONS]:
            try:
                good.append({"title": str(o.get("title") or "")[:60] if isinstance(o, dict) else "", "ops": check(deck, o, how, text)})
            except (ValueError, TypeError, deckio.DeckError) as e:
                bad.append(str(e))
        if good:
            return good[:1] if good[0]["ops"][0]["do"] == "redraw" else [g for g in good if g["ops"][0]["do"] != "redraw"]
        back = "\n".join(f"- {b}" for b in bad) or "- options が空"
    raise deckio.DeckError(f"直せなかった（{(bad or ['案が返らなかった'])[0][:160]}）。言い方を変えて、もう一度頼む")


def _subject(f: dict) -> str:
    """指摘の相手の呼び名（見出し・書いてある文の頭）。分からなければ空。"""
    target = f.get("target") or ""
    words = re.search(r"「.*」", target)
    head = re.search(r"\bh[12]\b", target.rsplit(">", 1)[-1])
    return ("見出し" if head else "") + (words[0] if words else "")


# 画面の「検査の結果」で使う、規則ごとの（どうなっているか, 会話での頼み方）。検査の文は作り手の言葉（舞台・変数・px）なので、言い直す。
# どうなっているかが None の規則は、検査の文をそのまま出す。{p} はページ（「3 ページ目」・「資料全体」）、{it} は相手
ADVICE = {
    "stage-overflow": ("ページの外にはみ出している", "{p}の{it}を、ページの中に収めて"),
    "safe-margin": ("ページの端に寄りすぎている", "{p}の{it}を、端から離して"),
    "text-clipped": ("途中で切れて、読めない所がある", "{p}の{it}が切れないようにして"),
    "box-overflow": ("枠からはみ出している", "{p}の{it}を、枠の中に収めて"),
    "text-overlap": ("テキストどうしが重なっているか、くっついている", "{p}の{it}が、ほかのテキストと重ならないようにして"),
    "figure-overlap": ("図形がテキストにかかっている", "{p}の図形を、{it}にかからないようにして"),
    "part-overlap": ("画像の上にテキストが載っている", "{p}の{it}と画像が重ならないようにして"),
    "hidden-text": ("隠れていて見えない", "{p}の{it}が見えるようにして"),
    "small-text": ("字が小さくて読みにくい", "{p}の{it}の字を大きくして"),
    "low-contrast": ("背景と色が近くて読みにくい", "{p}の{it}の色を、読みやすくして"),
    "missing-asset": ("画像を読み込めない", "{p}の読み込めない画像を、差し替えて"),
    "missing-font": ("字体を読み込めない", "{p}の字体を、読み込める字体にして"),
    "external-ref": ("外の場所にある物を使おうとしている", "{p}の外を参照している所を、資料の中のファイルに直して"),
    "script": ("使えない仕掛け（スクリプト）が入っていたので、外して描いた", "{p}のスクリプトを消して"),
    "page-root": ("ページの作りが崩れている", "{p}のページの作りを直して"),
    "page-file": ("ページのファイルが読めない", "{p}のファイルを直して"),
    "deck": ("資料の設定に誤りがある", "{p}の設定の誤りを直して"),
    "slot": ("絵を入れる枠の書き方に誤りがある", "{p}の絵の枠を直して"),
    "draw": ("1 枚絵の注文が足りない", "{p}に描く絵の内容を書き足して"),
    "drawn-text": ("テキストは絵の中にあり、検査では読めない", "{p}の絵の文字に間違いがないか見て"),
    "off-taste-color": ("デザインで決めた色ではない色がある", "{p}の色を、デザインで決めた色にそろえて"),
    "off-taste-font": ("デザインで決めた字体ではない字体がある", "{p}の字体を、デザインで決めた字体にそろえて"),
    "off-taste-size": ("デザインで決めた大きさではない字がある", "{p}の字の大きさを、デザインで決めた大きさにそろえて"),
    "too-much-text": (None, "{p}の文を短くして"),
    "media": ("動画や音声は、PDF と画像では止まって見える", "{p}の動画を、止めた 1 枚の絵にして"),
    "empty-slot": ("まだ描いていない絵がある", "{p}の絵を描いて"),
    "part-cropped": ("画像がページの端で切れている", "{p}の画像を、切れないように置き直して"),
    "talk-steps": ("語りの数が、動きの数と合っていない", "{p}の語りを、動きの数に合わせて"),
    "motion": ("動きの指定に誤りがある", "{p}の動きの指定を直して"),
    "css-dropped": ("使えない書き方を外して描いた", "{p}の使えない書き方を消して"),
    "image-size": ("画像が粗い", "{p}の画像を、大きいものに替えて"),
    "logo": ("ロゴがそのままでは見えないので、下に板を敷いた", "白いロゴを使うようにして"),
    "brand": ("主役の色が広すぎる", "{p}の色の付いた面を減らして"),
    "font-fallback": ("指定の字体が無いので、別の字体で描いた", "指定の字体で描けるようにして"),
    "font-embed": ("字体を埋め込めていない", "字体を埋め込めるようにして"),
}


def advice(no: int | None, f: dict) -> dict:
    """画面の 1 件分: {level, text（何がどうなっているか）, ask（会話でそのまま言える頼み方）}。no が None なら資料全体。"""
    what, ask = ADVICE.get(f["rule"], (None, "{p}の注意されている所を直して"))
    it = _subject(f)
    text = what or f["detail"]
    return {"level": f["level"], "text": f"{it}: {text}" if it and what else text,
            "ask": ask.format(p="資料全体" if no is None else f"{no} ページ目", it=it or "テキスト")}
