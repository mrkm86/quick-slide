"""直しで出た検査の誤りを、書き手に戻す。残った誤りは隠さずに言う。"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import prompts as P
from . import say as S
from .engine import deckio, edit, layers

PARALLEL = 4
TASTES = ("quiet", "pitch", "paper")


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
