"""変わったページだけを描き直す（`build --page`・`--changed`）。前の回の出力から、どのページをそのまま使えるかを決める。

前の回の `deck-info.json` に、資料全体の印（テイスト・ブランド・枠・字体・素材・芯の版）と、ページごとの印（HTML・題・描いた絵）を残す。
全体の印が違う・ページの数や並びが違う・画像が欠けているときは、全部を描く（前の回のものと混ざった出力を作らない）。
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from .codex_run import is_attempt_dir

WEB = Path(__file__).resolve().parents[1] / "web"


def _sum(x) -> str:
    return hashlib.sha256(json.dumps(x, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _mark(p: Path) -> tuple:
    return ((st := p.stat()).st_size, st.st_mtime_ns) if p.is_file() else (0, 0)


def _files(root: Path) -> list:
    return [(p.relative_to(root).as_posix(), *_mark(p)) for p in sorted(root.rglob("*"))
            if p.is_file() and not any(map(is_attempt_dir, p.relative_to(root).parts[:-1]))] if root.is_dir() else []


# ページから参照できるもの（どのページが使うかは、描くまで分からないので、替わったら全部を描く）
MATERIAL = {".png", ".jpg", ".jpeg", ".webp", ".avif", ".gif", ".svg", ".css", ".woff", ".woff2", ".ttf", ".otf"}


def _material(root: Path, out: Path | None) -> list:
    """資料のフォルダにある素材。出力（deck-info.json のあるフォルダ）・控え・置いた絵（ページごとの印で見る）は数えない。"""
    found = []
    for at, dirs, files in os.walk(root):
        here = Path(at)
        dirs[:] = sorted(d for d in dirs if d not in (".slide", ".git") and not is_attempt_dir(d) and not (here / d / "deck-info.json").is_file()
                         and here / d != root / "assets" / "gen" and (out is None or (here / d).resolve() != out.resolve()))
        found += [((here / f).relative_to(root).as_posix(), *_mark(here / f)) for f in sorted(files) if Path(f).suffix.lower() in MATERIAL]
    return found


def stamps(deck, taste, job: dict, out: Path | None = None) -> dict:
    """{deck, pages: [印]}。job は render.job_of の返り値。"""
    pages = []
    for p, talks in zip(job["pages"], [x.talks for x in deck.pages]):
        pics = [(k, v, Path(v).stat().st_mtime_ns if Path(v).is_file() else 0) for k, v in job["gen"].items() if k.startswith(p["id"] + "/")]
        pages.append(_sum([p, pics, talks]))
    whole = [{k: job[k] for k in ("title", "taste", "limits", "chrome", "player")}, [(f["family"], f["weight"], f["file"], *_mark(Path(f["file"]))) for f in job["faces"]], len(pages),
             _material(deck.root, out), _files(taste.dir), _files(WEB)]
    return {"deck": _sum(whole), "pages": pages}


def origin(deck, taste, job: dict, out: Path | None = None) -> tuple[str, int]:
    """PDF・PPTX・動画を「何から作ったか」の印と、そのもとがいちばん新しく替わった時刻（ns）。

    `stamps` と違って、資料の中身だけを見る。芯や字体の置き場・日時は入れない（画面の常駐と会話の側が、別の写しの芯を
    使っていても、同じ中身なら同じ印になる）。
    """
    material = _material(deck.root, out)
    pics = [(k, *_mark(Path(v))) for k, v in sorted(job["gen"].items())]
    sources = [deck.root / "deck.json", *(p.file for p in deck.pages if p.file)]
    newest = max([p.stat().st_mtime_ns for p in sources if p.is_file()] + [m[-1] for m in (*material, *pics)], default=0)
    brand = taste.brand
    return _sum([deck.raw, [(p.id, p.title, p.html, p.talks) for p in deck.pages], material, pics,
                 taste.name, taste.colors, [brand.primary, brand.accent, brand.font]]), newest


def plan(out: Path, now: dict, wanted: list[int]) -> tuple[list[int] | None, dict, dict]:
    """(描くページの番目, 前の検査, 前の deck-info)。全部描くなら (None, {}, {})。wanted（変わっていなくても描く）に、変わったページを足す。"""
    try:
        info = json.loads((out / "deck-info.json").read_text(encoding="utf-8"))
        rep = json.loads((out / "inspect.json").read_text(encoding="utf-8"))
        old = info["stamps"]
    except (OSError, ValueError, KeyError, TypeError):
        return None, {}, {}
    n = len(now["pages"])
    if old.get("deck") != now["deck"] or len(old.get("pages") or []) != n or len(rep.get("pages") or []) != n or not all((out / "slides" / f"slide-{i + 1:02d}.png").is_file() for i in range(n)):
        return None, {}, {}
    return sorted({*wanted, *(i for i in range(n) if old["pages"][i] != now["pages"][i])}), rep, info


def merge(rep: dict, before: dict, only: list[int]) -> dict:
    """描かなかったページの結果を、前の回から引き継ぐ。"""
    rep["pages"] = [p if i in only else {**before["pages"][i], "talk": p["talk"], "no": p["no"]} for i, p in enumerate(rep["pages"])]
    every = rep["doc"] + [f for p in rep["pages"] for f in p["findings"]]
    rep["errors"], rep["warnings"] = (sum(f["level"] == lv for f in every) for lv in ("error", "warn"))
    return rep
