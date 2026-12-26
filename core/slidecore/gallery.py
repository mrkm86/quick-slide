"""組み見本の一覧（文字）。見本の名前を知っているのはここだけで、検査も組み立ても見ない（ADR 0001）。"""
from __future__ import annotations

import re
from pathlib import Path

from . import tastes as T

RECIPES = Path(__file__).resolve().parent.parent / "dictionary"
# 見本の先頭のコメントの項目名（ADR 0009）
LABEL = {"choose": "合う", "avoid": "合わない", "composition": "組み", "applications": "使い所", "final": "最後に残る形", "max_parts": "要素の上限", "order": "出る順",
         "on_page": "紙面に足す一文", "replace": "替える所"}
KEYS = ("title", *LABEL)
# 一覧に並べる順（見せ方の近いものを隣に）。ここに無い名前は後ろに名前順で並べる
ORDER = ("cover", "section", "area-grid", "length-bars", "big-number", "contrast-table", "loop", "branch", "timeline",
         "cross-section", "place-map", "picture-and-figure", "full-picture", "quote", "closing")


def recipes() -> list[dict]:
    """同梱の見本 [{name, file, title, choose, …}]。説明は、見本の先頭のコメントから読む。"""
    out = []
    for f in RECIPES.glob("*.html"):
        m = re.match(r"\s*<!--(.*?)-->", f.read_text(encoding="utf-8"), re.S)
        said = dict(re.findall(r"^\s*(%s)\s*[:：]\s*(.+?)\s*$" % "|".join(KEYS), m.group(1) if m else "", re.M))
        out.append({"name": f.stem, "file": str(f), **{k: said.get(k, "") for k in KEYS}})
    return sorted(out, key=lambda r: (ORDER.index(r["name"]) if r["name"] in ORDER else len(ORDER), r["name"]))


def describe(r: dict) -> str:
    return "\n".join([f"{r['name']}（{r['title']}）", *(f"  {LABEL[k]}: {r[k]}" for k in LABEL if r[k]), f"  {r['file']}"])


def taste_line(name: str) -> str:
    """taste.md の最初の文（見出しを除く）。"""
    f = T.ROOT / name / "taste.md"
    lines = [ln.strip() for ln in (f.read_text(encoding="utf-8").splitlines() if f.is_file() else [])]
    return re.sub(r"^-\s*\*\*場面\*\*\s*[:：]\s*", "", next((ln for ln in lines if ln and not ln.startswith("#")), ""))
