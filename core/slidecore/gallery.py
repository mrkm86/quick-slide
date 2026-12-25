"""組み見本とテイストの一覧（文字の一覧と、並べた画像）。見本の名前を知っているのはここだけで、検査も組み立ても見ない（ADR 0001）。

辞書の 1 件は、芯の部分（選ぶ・避ける・組み方）と、描き方ごとの実現に分かれ、同じ id でつながる（docs/adr/0043）。"""
from __future__ import annotations

import json
import re
import shutil
import tempfile
from pathlib import Path

from . import deckio as D
from . import modes as M
from . import outputs as OUT
from . import render as R
from . import tastes as T

CORE = Path(__file__).resolve().parent.parent
RECIPES = CORE / "dictionary"
MOVING = M.SKILLS / "motion-slide" / "dictionary"      # 芯の見本と同じ名前で、時間の属性だけを足した HTML
EXAMPLE = CORE.parent / "samples" / "decks" / "meeting"
# 見本の先頭のコメントの項目名。title〜applications は動画の演出辞書（items[]）と同じ名前にして、互いの見本を読めるようにする。
# final〜on_page は止まった紙面のための項目で、辞書の側にはまだ無い（ADR 0009）
KEYS = ("title", "choose", "avoid", "composition", "applications", "final", "max_parts", "order", "on_page", "replace")
OPTIONAL = ("motion_orders", "pause")   # 時間のある描き方だけの項目（動きの並び・間の取り方）
LABEL = {"choose": "合う", "avoid": "合わない", "composition": "組み", "applications": "使い所", "final": "最後に残る形", "max_parts": "要素の上限", "order": "出る順",
         "on_page": "紙面に足す一文", "motion_orders": "動き", "pause": "間", "replace": "替える所"}
# 一覧に並べる順（見せ方の近いものを隣に）。ここに無い名前は後ろに名前順で並べる
ORDER = ("cover", "section", "area-grid", "length-bars", "big-number", "contrast-table", "loop", "branch", "timeline",
         "cross-section", "place-map", "picture-and-figure", "full-picture", "quote", "closing")


def _comment(f: Path) -> dict:
    m = re.match(r"\s*<!--(.*?)-->", f.read_text(encoding="utf-8"), re.S)
    said = dict(re.findall(r"^\s*(%s)\s*[:：]\s*(.+?)\s*$" % "|".join(KEYS + OPTIONAL), m.group(1) if m else "", re.M))
    return {"name": f.stem, "file": str(f), "from": "", **{k: said.get(k, "") for k in KEYS + OPTIONAL}}


def recipes() -> list[dict]:
    """同梱の見本 [{name, file, from, title, choose, …}]。説明は、見本の先頭のコメントから読む。"""
    return sorted((_comment(f) for f in RECIPES.glob("*.html")), key=lambda r: (ORDER.index(r["name"]) if r["name"] in ORDER else len(ORDER), r["name"]))


def entries() -> list[dict]:
    """同梱の辞書の 1 件ずつ。同じ id で、芯（選ぶ・避ける・組み方）と描き方ごとの実現（ways）をつなぐ（ADR 0043）。

    ways は {html: 見本のファイル, image: [{type, says}], motion: {file, orders, pause}}。無い鍵は、まだ無い。
    芯に見本の無い見せ方（1 枚の絵の型だけがあるもの）も、同じ項目名の 1 件として後ろに並べる。
    """
    out = [{**r, "ways": {"html": r["file"]}} for r in recipes()]
    by = {r["name"]: r for r in out}
    for t in M.image().types():
        way = {"type": t["id"], "says": t["composition"]}
        if t.get("of"):
            by[t["of"]]["ways"].setdefault("image", []).append(way)
        else:
            out.append({**{k: t.get(k, "") for k in KEYS + OPTIONAL}, "name": t["id"], "from": "", "file": "", "ways": {"image": [way]}})
    for f in sorted(MOVING.glob("*.html")):
        r = _comment(f)
        by[f.stem]["ways"]["motion"] = {"file": str(f), "orders": r["motion_orders"], "pause": r["pause"]}
    return out


def ways_line(ways: dict) -> str:
    said = {"html": lambda v: "見本あり", "image": lambda v: "型 " + "・".join(w["type"] for w in v), "motion": lambda v: "段の付いた見本あり"}
    return "・".join(f"{M.NAMES[m]}＝{said[m](ways[m]) if ways.get(m) else 'まだ無い'}" for m in M.MODES)


def outside(cfg: dict) -> tuple[list[dict], list[str]]:
    """設定の dictionary（フォルダか .json の並び）にある、外の見本と辞書。(見本, 読めなかったこと)。読むだけで、写さない。

    *.html は同梱と同じ先頭のコメント、*.json は動画の演出辞書の形（{items: [{title, choose, avoid, …}]}）。
    """
    out, notes = [], []
    places = cfg.get("dictionary") or []
    for x in [places] if isinstance(places, str) else places:
        root = Path(str(x)).expanduser()
        files = [root] if root.is_file() else sorted([*root.glob("*.html"), *root.glob("*.json")]) if root.is_dir() else []
        if not files:
            notes.append(f"設定の dictionary に書いた所に、見本（.html・.json）が無い: {x}")
        for f in files:
            try:
                if f.suffix == ".html":
                    r = _comment(f)
                    out += [{**r, "from": root.name}] if r["title"] else []        # 説明の無い HTML は見本とみなさない
                    continue
                raw = json.loads(f.read_text(encoding="utf-8"))
                items = raw.get("items") if isinstance(raw, dict) else None
                for i, it in enumerate(items if isinstance(items, list) else []):
                    if isinstance(it, dict) and isinstance(it.get("title"), str) and "say" not in it:       # say のあるものは言い方の辞書（phrases.py が読む）
                        text = {k: "・".join(map(str, v)) if isinstance(v := it.get(k) or "", list) else str(v) for k in KEYS + OPTIONAL}
                        out.append({"name": str(it.get("id") or i + 1), "file": str(f), "from": root.stem, **text})
            except (OSError, ValueError) as e:
                notes.append(f"見本を読めない: {f}（{str(e)[:80]}）")
    return out, notes


def describe(r: dict) -> str:
    head = f"{r['name']}（{r['title']}）" + (f" ［{r['from']}" + ("］" if r["file"].endswith(".html") else "・文字だけ］") if r["from"] else "")
    ways = r.get("ways") or {}
    image, moving = ways.get("image") or [], ways.get("motion")
    return "\n".join([head, *(f"  {LABEL[k]}: {r[k]}" for k in LABEL if r[k]),
                      *(f"  絵への言葉（型 {w['type']}）: {w['says']}" for w in image if w["says"] != r["composition"]),
                      *([f"  描き方: {ways_line(r['ways'])}"] if r.get("ways") else []), *([f"  {r['file']}"] if r["file"] else []),
                      *([f"  動きの順: {moving['orders']}（間: {moving['pause']}）", f"  {moving['file']}"] if moving else [])])


def moving() -> list[dict]:
    """動きの付いた同梱の見本（recipe_deck に渡せる形）。"""
    return [{**r, "file": r["ways"]["motion"]["file"], "mode": "motion"} for r in entries() if r["ways"].get("motion")]


def recipe_deck(taste: str, root: Path, rs: list[dict] | None = None) -> D.Deck:
    """見本（省けば同梱の全部）を 1 冊に並べた資料（使い捨てのフォルダに作る）。"""
    (root / "pages").mkdir(parents=True, exist_ok=True)
    pages = []
    for i, r in enumerate(recipes() if rs is None else rs, 1):
        pid = r["name"] if D.ID.fullmatch(r["name"]) and not r["from"] else f"outside-{i}"       # 外の見本は、名前が使えない字だったり同じだったりする
        src = Path(r["file"])
        html = src.read_text(encoding="utf-8")
        file = f"pages/{pid}/page.html" if r["from"] else f"pages/{pid}.html"
        (root / file).parent.mkdir(parents=True, exist_ok=True)
        (root / file).write_text(html, encoding="utf-8")
        for ref in set(re.findall(r"""(?:src|href)\s*=\s*["']([^"'#?]+)|url\(\s*["']?([^"')#?]+)""", html)) if r["from"] else ():        # 外の見本の隣にある画像も並べる（見本のフォルダの中だけ）
            rel = next(x for x in ref if x)
            own = (src.parent / rel).resolve() if not re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:|[/\\]", rel) else None
            if own and own.is_file() and own.is_relative_to(src.parent.resolve()):
                to = (root / file).parent / own.relative_to(src.parent.resolve())
                to.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(own, to)
        head = re.search(r"<h[12][^>]*>(.*?)</h[12]>", html, re.S)
        title = re.sub(r"\s+", "", re.sub(r"<[^>]+>", "", head.group(1))) if head else r["title"]
        pages.append({"id": pid, "file": file, "title": title, **({"mode": r["mode"]} if r.get("mode") else {})})
    (root / "deck.json").write_text(json.dumps({"title": f"組み見本（{Path(taste).name}）", "taste": taste, "pages": pages}, ensure_ascii=False), encoding="utf-8")
    return D.load(root)


def _shoot(deck: D.Deck, taste: T.Taste, to: Path) -> list[Path]:
    to.mkdir(parents=True, exist_ok=True)
    job, _ = R.job_of(deck, taste, out={"html": str(to / "deck.html"), "shots": str(to)})
    R.run(job)
    return [to / f"slide-{p.no:02d}.png" for p in deck.pages]


def catalog(name: str | None, out: Path, brand=None, more: list[dict] = ()) -> Path:
    """組み見本の一覧の画像（テイスト 1 つにつき 1 枚）。more は外の見本（HTML のあるものだけ並べる）。"""
    rs = recipes() + [r for r in more if r["file"].endswith(".html")]
    with tempfile.TemporaryDirectory(prefix="slide-core-") as tmp:
        t = T.load(name, Path.cwd(), brand)
        deck = recipe_deck(name or D.DEFAULT_TASTE, Path(tmp), rs)
        ims = OUT.sheets(_shoot(deck, t, Path(tmp) / "shots"), [f"{r['name']}｜{r['title']}" for r in rs], deck.title)
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"catalog-{t.name}.png"
        for i, im in enumerate(ims):
            im.save(path if i == 0 else path.with_name(f"catalog-{t.name}-{i + 1}.png"), optimize=True)
    return path


def tastes(out: Path, brand=None) -> Path:
    """同じ 4 ページを、同梱のテイストごとに並べた画像。"""
    pngs, labels = [], []
    with tempfile.TemporaryDirectory(prefix="slide-core-") as tmp:
        deck = D.load(EXAMPLE)
        for name in T.bundled():
            shots = _shoot(deck, T.load(name, EXAMPLE, brand), Path(tmp) / name)[:4]
            pngs += shots
            labels += [f"{name}｜{p.title}" for p in deck.pages[:4]]
        out.mkdir(parents=True, exist_ok=True)
        path = out / "tastes.png"
        OUT.sheets(pngs, labels, "テイスト（同じページを着せ替えたもの）")[0].save(path, optimize=True)
    return path


def taste_line(name: str) -> str:
    """taste.md の最初の文（見出しを除く）。"""
    f = T.ROOT / name / "taste.md"
    lines = [ln.strip() for ln in (f.read_text(encoding="utf-8").splitlines() if f.is_file() else [])]
    return re.sub(r"^-\s*\*\*場面\*\*\s*[:：]\s*", "", next((ln for ln in lines if ln and not ln.startswith("#")), ""))
