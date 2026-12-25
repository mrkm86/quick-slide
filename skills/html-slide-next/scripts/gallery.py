"""組み見本とテイストの一覧（文字の一覧と、並べた画像）。見本の名前を知っているのはここだけで、検査も組み立ても見ない（ADR 0001）。"""
from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path

import deckio as D
import outputs as OUT
import render as R
import tastes as T

SKILL_ROOT = Path(__file__).resolve().parent.parent
RECIPES = SKILL_ROOT / "recipes"
EXAMPLE = SKILL_ROOT / "examples" / "meeting"
KEYS = ("見せ方", "合う", "合わない", "替える所")
# 一覧に並べる順（見せ方の近いものを隣に）。ここに無い名前は後ろに名前順で並べる
ORDER = ("cover", "section", "area-grid", "length-bars", "big-number", "contrast-table", "loop", "branch", "timeline",
         "cross-section", "place-map", "picture-and-figure", "full-picture", "quote", "closing")


def recipes() -> list[dict]:
    """[{name, file, 見せ方, 合う, 合わない, 替える所}]。説明は、見本の先頭のコメントから読む。"""
    out = []
    for f in RECIPES.glob("*.html"):
        m = re.match(r"\s*<!--(.*?)-->", f.read_text(encoding="utf-8"), re.S)
        said = dict(re.findall(r"^\s*(%s)\s*[:：]\s*(.+?)\s*$" % "|".join(KEYS), m.group(1) if m else "", re.M))
        out.append({"name": f.stem, "file": str(f), **{k: said.get(k, "") for k in KEYS}})
    return sorted(out, key=lambda r: (ORDER.index(r["name"]) if r["name"] in ORDER else len(ORDER), r["name"]))


def recipe_deck(taste: str, root: Path) -> D.Deck:
    """全部の見本を 1 冊に並べた資料（使い捨てのフォルダに作る）。"""
    (root / "pages").mkdir(parents=True, exist_ok=True)
    pages = []
    for r in recipes():
        html = Path(r["file"]).read_text(encoding="utf-8")
        (root / "pages" / f"{r['name']}.html").write_text(html, encoding="utf-8")
        head = re.search(r"<h[12][^>]*>(.*?)</h[12]>", html, re.S)
        title = re.sub(r"\s+", "", re.sub(r"<[^>]+>", "", head.group(1))) if head else r["見せ方"]
        pages.append({"id": r["name"], "file": f"pages/{r['name']}.html", "title": title})
    (root / "deck.json").write_text(json.dumps({"title": f"組み見本（{taste}）", "taste": taste, "pages": pages}, ensure_ascii=False), encoding="utf-8")
    return D.load(root)


def _shoot(deck: D.Deck, taste: T.Taste, to: Path) -> list[Path]:
    to.mkdir(parents=True, exist_ok=True)
    job, _ = R.job_of(deck, taste, out={"html": str(to / "deck.html"), "shots": str(to)})
    R.run(job)
    return [to / f"slide-{p.no:02d}.png" for p in deck.pages]


def catalog(name: str | None, out: Path) -> Path:
    """組み見本の一覧の画像（テイスト 1 つにつき 1 枚）。"""
    with tempfile.TemporaryDirectory(prefix="html-slide-next-") as tmp:
        t = T.load(name, Path.cwd())
        deck = recipe_deck(name or D.DEFAULT_TASTE, Path(tmp))
        ims = OUT.sheets(_shoot(deck, t, Path(tmp) / "shots"), [f"{r['name']}｜{r['見せ方']}" for r in recipes()], deck.title)
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"catalog-{t.name}.png"
        for i, im in enumerate(ims):
            im.save(path if i == 0 else path.with_name(f"catalog-{t.name}-{i + 1}.png"), optimize=True)
    return path


def tastes(out: Path) -> Path:
    """同じ 4 ページを、同梱のテイストごとに並べた画像。"""
    pngs, labels = [], []
    with tempfile.TemporaryDirectory(prefix="html-slide-next-") as tmp:
        deck = D.load(EXAMPLE)
        for name in T.bundled():
            shots = _shoot(deck, T.load(name, EXAMPLE), Path(tmp) / name)[:4]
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
