"""1 文から 1 冊: 筋を決める → ページを並べて書く → 描いて検査する → 誤りを書き手に戻す（2 回まで）。残った誤りは隠さずに言う。"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import prompts as P
from . import say as S
from .engine import deckio, edit, gallery, layers
from .writer import WriterFailed

PARALLEL = 4
FIXES = 2
MODES = ("html", "image", "motion")
TASTES = ("quiet", "pitch", "paper")
MATERIAL = re.compile(r"[^\s「」『』、。（）()]+\.(?:md|txt|csv)", re.I)
MAX_MATERIAL = 60_000


def material_of(work: Path, text: str, given: str) -> tuple[str, list[str]]:
    """貼った文章と、頼みごとに名前の出てくる作業フォルダの中のファイル（.md・.txt・.csv）。(素材, 読んだファイル)。"""
    parts, names = [given.strip()] if given.strip() else [], []
    for name in dict.fromkeys(MATERIAL.findall(text)):
        for cut in range(len(name)):                       # 「これはnotes.md」のように、前の字とくっついていてもよい
            f = (work / name[cut:]).resolve()
            if f.is_relative_to(work.resolve()) and f.is_file():
                parts.append(f"## {f.name}\n{f.read_text(encoding='utf-8', errors='replace')}")
                names.append(f.name)
                break
        else:
            raise deckio.DeckError(f"作業フォルダに {name} が無い")
    whole = "\n\n".join(parts)
    if len(whole) > MAX_MATERIAL:                          # 黙って切らない
        raise deckio.DeckError(f"素材が長すぎる（{len(whole):,} 字。{MAX_MATERIAL:,} 字まで）。使う所を選んで貼る")
    return whole, names


def taste_names() -> list[tuple[str, str]]:
    return [(t, gallery.taste_line(t)) for t in TASTES]


def _numbers(t: str) -> set[str]:
    return {m.replace(",", "") for m in re.findall(r"\d[\d,]*(?:\.\d+)?", t)}


def plan(ask, text: str, material: str) -> dict:
    back = ""
    for _ in range(2):
        got = ask(P.outline(text, material, taste_names(), back))
        try:
            return _plan(got, S.in_ask(text) | _numbers(material))
        except (ValueError, TypeError, KeyError, AttributeError) as e:
            back = f"- {e}"
    raise deckio.DeckError(f"資料の筋を決められなかった（{back[2:160]}）。頼み方を変えて、もう一度")


def _plan(raw: dict, known: set[str]) -> dict:
    pages = raw["pages"]
    if not isinstance(pages, list) or not 1 <= len(pages) <= 30:
        raise ValueError("pages は 1〜30 枚")
    out, seen = [], set()
    for i, p in enumerate(pages, 1):
        pid = re.sub(r"[^a-z0-9-]+", "-", str(p.get("id") or "").lower()).strip("-")[:30] or f"page-{i}"
        while pid in seen:
            pid += "-2"
        seen.add(pid)
        title, mode = str(p["title"]).strip(), p.get("mode") if p.get("mode") in MODES else "html"
        if not title:
            raise ValueError(f"{i} 枚目の題が無い")
        draw = p.get("draw") if mode == "image" else None
        if mode == "image" and not (isinstance(draw, dict) and draw.get("words") and draw.get("scene")):
            raise ValueError(f"{i} 枚目は image なので、draw に words と scene が要る")
        talk = p.get("talk") or ""
        talk = [str(x) for x in talk] if isinstance(talk, list) else str(talk)
        out.append({"id": pid, "title": title, "mode": mode, "show": str(p.get("show") or ""), "facts": [str(x) for x in p.get("facts") or []], "recipe": str(p.get("recipe") or ""), "talk": talk,
                    **({"draw": {"words": [str(w) for w in draw["words"]][:3], "scene": str(draw["scene"])}} if draw else {})})
    more = S.new_numbers(_said({"pages": out}), known)
    if more:
        raise ValueError(f"もとに無い数字がある: {'・'.join(more)}（素材に無い数字は書かない）")
    brand = raw.get("brand")
    return {"title": str(raw.get("title") or out[0]["title"]).strip(), "slug": re.sub(r"[^a-z0-9-]+", "-", str(raw.get("slug") or "").lower()).strip("-")[:40] or "deck",
            "taste": raw.get("taste") if raw.get("taste") in TASTES else "quiet", "brand": brand if isinstance(brand, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", brand) else None, "pages": out}


def _said(pl: dict) -> list[str]:
    """筋の中の、資料に出る文（見せ方のメモは入れない）。"""
    return [x for p in pl["pages"] for x in (p["title"], *p["facts"], *([p["talk"]] if isinstance(p["talk"], str) else p["talk"]), *p.get("draw", {}).get("words", []))]


def write_page(ask, pl: dict, no: int, text: str, material: str, known: set[str]) -> str:
    """1 ページの HTML。形が崩れていたら 1 度だけ書き直させ、それでもだめなら題だけのページにして、画面で分かるようにする。"""
    taste = P._doc(f"core/tastes/{pl['taste']}/taste.md")
    back = ""
    for _ in range(2):
        html = str(ask(P.page(pl, no, text, material, taste, back)).get("html") or "")
        why = "html が <section> で始まっていない" if not re.match(r"\s*(?:<!--.*?-->\s*)?<section", html, re.S) else ""
        more = S.new_numbers(S.said(html), known) if not why else []
        if not why and not more:
            return html.strip() + "\n"
        back = "- " + (why or f"もとに無い数字がある: {'・'.join(more)}")
    raise deckio.DeckError(back[2:120])


def blank(title: str) -> str:
    return f'<section data-title-ok>\n  <h2>{title.replace("&", "&amp;").replace("<", "&lt;")}</h2>\n  <p>このページは、まだ書けていない。</p>\n</section>\n'


def make(work: Path, ask, build: Callable[[Path], dict], tell: Callable[..., None], text: str, given: str) -> tuple[Path, dict, list[str]]:
    """(資料のフォルダ, 検査, 伝えること)。"""
    material, names = material_of(work, text, given)
    tell("素材を読んで、資料の筋を決めている" if material else "資料の筋を決めている")
    pl = plan(ask, text, material)
    todo = [i for i, p in enumerate(pl["pages"], 1) if p["mode"] != "image"]
    tell(f"全部で {len(pl['pages'])} ページ。いま {len(todo)} ページを書いている", plan=[p["title"] for p in pl["pages"]])
    known = S.in_ask(text) | _numbers(material) | _numbers(" ".join(_said(pl)))
    notes, done, htmls = [f"素材に {'・'.join(names)} を読んだ"] if names else [], [], {}

    def one(no: int) -> None:
        try:
            htmls[no] = write_page(ask, pl, no, text, material, known)
        except (deckio.DeckError, WriterFailed) as e:
            if getattr(e, "stops", False):
                raise
            htmls[no] = blank(pl["pages"][no - 1]["title"])
            notes.append(f"{no} ページ目は書けなかった（{e}）。「{no} ページ目を作り直して」と頼める")
        done.append(no)
        tell(f"{len(todo)} ページ中 {len(done)} ページを書いた")
    with ThreadPoolExecutor(PARALLEL) as ex:
        for f in [ex.submit(one, no) for no in todo]:
            f.result()
    root = _folder(work, pl["slug"])
    (root / "pages").mkdir(parents=True)
    specs = []
    for i, p in enumerate(pl["pages"], 1):
        s = {"id": p["id"], "title": p["title"], **({"mode": p["mode"]} if p["mode"] != "html" else {})}
        if i in htmls:
            s["file"] = f"pages/{i:02d}-{p['id']}.html"
            (root / s["file"]).write_text(htmls[i], encoding="utf-8", newline="\n")
        if p.get("draw"):
            s["draw"] = p["draw"]
        specs.append({**s, "talk": p["talk"]})
    raw = {"title": pl["title"], "taste": pl["taste"], **({"brand": pl["brand"]} if pl["brand"] else {}), "pages": specs}
    (root / "deck.json").write_text(json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    rep = build(root)
    for _ in range(FIXES):
        try:
            rep, again = repair(root, ask, build, tell, rep)
        except WriterFailed as e:                            # 資料はできている。誤りは残って、文で出る
            notes.append(f"誤りの直しは考えられなかった（{e}）")
            break
        if not again:
            break
    return root, rep, notes


def errors(p: dict) -> list[str]:
    return [f"{f['target']}: {f['detail']}" + (f"（直し方: {f['fix']}）" if f.get("fix") else "") for f in p["findings"] if f["level"] == "error"]


def repair(root: Path, ask, build, tell, rep: dict, only: set[str] | None = None, layer: str = "whole", onto: str = "") -> tuple[dict, bool]:
    """誤りのあるページを 1 回だけ書き手に戻す。(検査, 何か直したか)。layer のほかを変えた直しと、数字を足した直しは使わない。onto は、直しをまとめる先の控え。"""
    deck = deckio.load(root)
    bad = [p for p in rep["pages"] if errors(p) and deck.pages[p["no"] - 1].mode != "image" and (only is None or p["id"] in only)]
    if not bad:
        return rep, False
    tell("検査で見つかった誤りを直している: " + "・".join(f"{p['no']} ページ目" for p in bad))

    def one(p: dict) -> dict | None:
        page = deck.pages[p["no"] - 1]
        html = str(ask(P.fix(page, errors(p), layer)).get("html") or "")
        if "<section" not in html or S.new_numbers(S.said(html), layers.numbers(page.html)):
            return None
        return {"do": "page", "page": page.id, "layer": "text" if layer == "look" else layer, "look": layer == "look", "html": html.strip() + "\n"}
    with ThreadPoolExecutor(PARALLEL) as ex:
        ops = [o for o in ex.map(one, bad) if o]
    done = 0
    for o in ops:
        try:
            edit.apply_all(root, [o], seen={p.id: edit.mark(p.html) for p in deck.pages}, onto=onto)
            done += 1
        except deckio.DeckError:
            continue                                         # 読めない直しは使わない。誤りは残って、文で出る
    return (build(root), True) if done else (rep, False)


def _folder(work: Path, slug: str) -> Path:
    root, n = work / slug, 1
    while root.exists():
        n += 1
        root = work / f"{slug}-{n}"
    return root
