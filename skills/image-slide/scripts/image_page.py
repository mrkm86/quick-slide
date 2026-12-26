"""1 枚絵のページ（deck.json の `mode: image`）。描き方の中身はここだけが知り、資料の組み立て・帯・検査・出力は芯が受け持つ（ADR 0040）。

    {"id": "cover", "mode": "image", "title": "…", "draw": {"words": ["題", "補う一文"], "scene": "描く場面"}}

- `words`   絵の中に描く文字。1 つ目が主役。省けばページの title
- `scene`   何を・どんな様子で描くか（文）
- `layout`  持ち込みのレイアウトの YAML のパス（任意。部品の文字も渡すなら {file, parts}）
- `type` …  image-slide の台本の 1 枚（型とキー）をそのまま書いてもよい（表・グラフ・比べるなど、中身の形を渡したいとき）

芯は、これを「全面に 1 枚の絵の枠を敷いた <section>」として受け取る。だから、描く・直す（revise）・前の絵を残す・一覧・仮の面は、挿絵と同じ道を通る。
"""
from __future__ import annotations

import hashlib
import html
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.append(str(HERE))
import compose as C  # noqa: E402
import layout as L  # noqa: E402
import layouts as Y  # noqa: E402
import prompt as P  # noqa: E402
import script_io as S  # noqa: E402
import styles as ST  # noqa: E402

SLOT = "page"
SIMPLE = {"words", "scene", "layout"}


def words_list(page, raw) -> list[str] | None:
    """番号で呼べる、描く文字の並び（deck.json の draw.words。省いてあれば題）。型で書いた注文は、文字が中身の形に散らばっているので None。"""
    raw = raw if isinstance(raw, dict) else {}
    if "type" in raw:
        return None
    words = raw.get("words")
    return [page.title] if words is None else [words] if isinstance(words, str) else [w for w in words if isinstance(w, str)] if isinstance(words, list) else []


def spec_of(page, raw) -> dict:
    """`draw` を、台本の 1 枚（型とキー）にそろえる。誤りは ValueError。"""
    raw = {} if raw is None else raw
    if not isinstance(raw, dict):
        raise ValueError("draw は {words, scene} で書く")
    if "type" in raw:
        spec = dict(raw)
    else:
        extra = sorted(set(raw) - SIMPLE)
        if extra:
            raise ValueError(f"draw に知らないキー: {', '.join(extra)}（使えるのは words・scene・layout。型で書くなら type を入れる）")
        words = raw.get("words")
        words = [page.title] if words is None else [words] if isinstance(words, str) else words
        if not isinstance(words, list) or not words or not all(isinstance(w, str) and w.strip() for w in words):
            raise ValueError("draw の words は、描く文字の配列で書く（1 つ目が主役）")
        if not isinstance(raw.get("scene", ""), str):
            raise ValueError("draw の scene は文字で書く")
        spec = {"type": "statement", "headline": words[0].strip()}
        if words[1:]:
            spec["body"] = "\n".join(w.strip() for w in words[1:])
        if raw.get("scene", "").strip():
            spec["_visual"] = raw["scene"].strip()
        if raw.get("layout"):
            spec["_layout"] = raw["layout"]
    typ = spec.get("type")
    if not isinstance(typ, str) or typ not in S.TYPES:
        raise ValueError(f"draw の type「{typ}」は無い（使えるのは {'・'.join(S.TYPES)}）")
    keys, _, required = S.TYPES[typ]
    wrong = sorted(k for k in set(spec) - keys - S.COMMON_KEYS if not k.startswith("_"))
    lack = [k for k in required if spec.get(k) in (None, "", [], {})]
    if wrong or lack:
        raise ValueError(f"draw（{typ}）: " + "・".join([*(f"知らないキー {k}" for k in wrong), *(f"{k} が無い" for k in lack)]))
    if page.characters is not None:
        spec["_characters"] = page.characters
    return spec


def words_of(spec: dict) -> list[str]:
    """絵の中に描く文字（検品と代替テキストに使う）。"""
    out: list[str] = []

    def walk(v):
        if isinstance(v, str):
            out.append(S.plain(v))
        elif isinstance(v, dict):
            for k, x in v.items():
                if k != "image" and not k.startswith("_"):
                    walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            out.append(str(v))
    hidden = S.COMMON_KEYS | S.LAYOUT_KEYS.get(spec["type"], set()) | {"hide_text", "highlight", "current"}
    if S.image_only(spec):
        hidden |= {"kicker", "headline", "body"}
    walk({k: (S.free_texts(v) if k == "body" and spec["type"] == "free" else v) for k, v in spec.items() if k not in hidden})
    if isinstance(spec.get("_layout"), dict):
        walk(spec["_layout"].get("parts") or {})
    return [w for w in out if w.strip()]


def section(page, raw) -> tuple[str, list[str]]:
    """芯が受け取る (ページの HTML, 絵の中の文字)。全面の絵の枠が 1 つ。文字は絵の中にあるので、代替テキストに写す。"""
    spec = spec_of(page, raw)
    words = words_of(spec)
    order = spec.get("_visual") or "・".join(words) or page.title
    return (f'<section{"" if S.TYPES[spec["type"]][1] and page.no > 1 else " data-chrome=none"}>'
            f'<img data-gen="{html.escape(order, quote=True)}" data-slot="{SLOT}" data-gen-role="background" data-aspect="16:9" '
            f'alt="{html.escape(" ／ ".join(words) or page.title, quote=True)}"></section>'), words


def foot_font() -> str | None:
    """フッタの字体のファイル（前の呼び方が、字体を指定しないテーマで使う太字）。"""
    return C.font_path({"font": ""}, {})


def logo_spot(deck, page, taste, picture, logo, white=None, position: str = "bottom-right") -> dict:
    """1 枚絵のページの、ロゴの置き場。絵の画素を見て、前の口（image_slide.py deck）と同じ計算で決める（compose.place_logo）。
    返り値は {off: True} か、engine.mjs がそのまま載せる {corner, box, white, plate, plateBox, radius}。"""
    spec = spec_of(page, page.draw)
    style, theme, _ = look_of(deck, taste)
    # 本文のページか。言葉と場面だけで注文した 1 枚目は表紙なので、空いた角にだけ置く（型で書いた 1 枚目は、型のとおり）
    body = S.TYPES[spec["type"]][1] and (page.no > 1 or "type" in (page.draw or {}))
    footer = body and str(deck.raw.get("footer") or "").strip()
    wants, bleed = body, body and style["bleed"]
    im, _ = C.normalize(Path(picture), theme["background"])
    rgba, geo = C.read_logo(Path(logo), L.row_mid(bool(footer or body and deck.raw.get("page_numbers", True))))
    mark = {**geo, "lum": C._logo_lum(rgba), "white_lum": C._logo_lum(C.read_logo(Path(white))[0]) if white else None}
    band = "ok" if wants and not bleed and C.band_check(im)["ok"] else None
    # 帯を頼んだのに空いていない絵は、全面の絵と同じく、空いた角（無ければ地を敷いて）に置く
    got = C.place_logo(im, mark, band=band, position=position, bleed=bool(bleed or wants and not band), background=theme["background"])
    if got.get("off"):
        return {"off": True}
    return {"corner": got["corner"], "box": [got["x"], got["y"], got["w"], got["h"]], "white": got["variant"] == "white",
            "plate": got["plate"], "plateBox": list(got["plate_box"]) if got["plate"] else None, "radius": L.LOGO_STICKER_RADIUS if got["sticker"] else 0}


def look_of(deck, taste) -> tuple[dict, dict, str]:
    """(スタイル, 色, スタイルへの追加の注文)。色はブランドから導いた役割の色、画風はテイストの文。"""
    d = deck.raw.get("draw") or {}
    c = taste.colors
    theme = {"background": c["--bg"], "ink": c["--ink"], "primary": c["--key"], "accent": c["--accent"], "muted": c["--sub"], "surface": c["--surface"]}
    spec = d.get("style")
    if spec and spec not in ST.BUILTIN and not Path(spec).expanduser().is_absolute():
        spec = str(deck.root / spec)
    style = ST.load(spec)
    if style["one_page"]:
        raise S.ScriptError(f"スタイル {style['name']} は資料全体を 1 枚にするもの。ページには使えない")
    if d.get("look"):
        if d["look"] not in ST.IMAGE_LOOKS:
            raise S.ScriptError(f"draw の look は {' / '.join(ST.IMAGE_LOOKS)} のどれか")
        style = {**style, "image_look": d["look"]}
    note = d.get("note") or ("" if spec or d.get("look") else taste.image_style)
    return style, theme, note


def order(deck, page, raw, taste) -> dict:
    """描く注文: {text, key, stamp, refs, finish}。鍵は「何を描くか」だけから作る（ほかのページ・テイスト・ブランドを替えても描き直さない。
    色と画風をそろえ直すのは fill --restyle）。"""
    spec = spec_of(page, raw)
    style, theme, note = look_of(deck, taste)
    old = {"title": deck.title, "dir": deck.root, "slides": [{"no": p.no, "type": spec["type"], "spec": spec if p is page else {"type": "statement", "headline": p.title}} for p in deck.pages]}
    me = {"no": page.no, "type": spec["type"], "spec": spec}
    lays = {}
    if spec.get("_layout"):
        want = spec["_layout"] if isinstance(spec["_layout"], dict) else {"file": spec["_layout"]}
        f = Path(str(want.get("file") or "")).expanduser()
        lays = Y.load([str(f if f.is_absolute() else deck.root / f)])
        me["spec"] = {**spec, "_layout": {"name": next(iter(lays)), "parts": want.get("parts")}}
    got = P.build(old, me, theme, style=style, style_note=note, band="bleed" if style["bleed"] else S.TYPES[spec["type"]][1], layouts=lays)
    refs = [Path(x["path"]) for x in got["images"] if x["path"]]
    if got["layout"] and got["layout"]["spec"]["reference"]:
        refs.append(Path(got["layout"]["spec"]["reference"]))
    refs += [Path(c["path"]) for c in got["characters"]]
    sums = [hashlib.sha256(p.read_bytes()).hexdigest()[:16] for p in refs]
    what = {k: v for k, v in spec.items() if k not in ("talk", "id") and k != "_characters"}
    who = [[c["name"], c["pose"]] for c in got["characters"]]
    key = hashlib.sha256(json.dumps({"page": 1, "what": what, "who": who, "refs": sums, "layout": [got["layout"]["spec"]["composition"], got["layout"]["parts"]] if got["layout"] else ""},
                                    ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12]
    stamp = hashlib.sha256(json.dumps([theme, style["text"], style.get("image_look"), note], ensure_ascii=False).encode()).hexdigest()[:8]

    # 下端の帯を空けるように頼んだページ（フッタ・ページ番号・ロゴを載せる本文のページ。全面に描かせるスタイルは除く）
    band = bool(S.TYPES[spec["type"]][1] and not style["bleed"]
                and (deck.raw.get("logo") or taste.brand.logo or deck.raw.get("footer") or deck.raw.get("page_numbers", True)))

    def finish(path: Path) -> dict | None:
        """返った絵を 16:9 の 1920×1080 にそろえる（透けた所は地の色に・横に長ければ少し切る・足りなければ地の色で足す）。
        帯を頼んだのに空いていなければ、描き直しの理由 {notice} を返す。"""
        im, _ = C.normalize(path, theme["background"])
        im.save(path, "PNG")
        got = C.band_check(im) if band else {"ok": True}
        return None if got["ok"] else {**got, "notice": C.band_notice(got)}
    return {"text": got["text"], "key": key, "style": stamp, "refs": refs, "finish": finish, "words": words_of(spec)}
