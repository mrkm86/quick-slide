"""テイスト（tastes/<名前>/ の taste.css・taste.json・taste.md）。ブランドの色を、どの役割に使うかを決める（ADR 0004・0008）。

- 名前は同梱のもの、パス（/ か . を含む）は持ち込みのフォルダ（deck.json のあるフォルダから）
- 色は taste.json の colors に、役割 → 式で書く（式は palette.py）。実際の色は、ブランドの色から作るときに 1 度だけ計算する
- taste.css に色の役割（--bg など）を直に書いたら、ブランドと無関係な「決まった色」になる
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import brands as BR
from . import fonts as F
from . import palette as P
from . import places as PL
from .deckio import DEFAULT_TASTE, DeckError

ROOT = Path(__file__).resolve().parent.parent / "tastes"
SKILL = "slide"
# 色のほかに、テイストが必ず決める変数（役割の名前）。色の役割は P.ROLES と P.DERIVED
VARS = ("--font-head", "--font-body", "--font-num", "--weight-head", "--weight-num", "--track-head", "--leading",
        "--t-giant", "--t-cover", "--t-figure", "--t-head", "--t-lead", "--t-body", "--t-note",
        "--pad-x", "--pad-top", "--pad-bottom", "--gap", "--space-1", "--space-2", "--space-3", "--space-4",
        "--rule", "--hair", "--radius", "--line", "--line-strong")
LIMITS = {"min_text": 24, "min_note": 18, "max_chars": 320, "safe": 40, "contrast": 4.5, "contrast_large": 3.0,
          "large": 36, "large_bold": 28, "line_contrast": 1.5}
MOTION = {"move": 1.0, "pause": 1.0}          # 動きの調子（既定の長さに掛ける倍率）: move は 1 つの動きの長さ、pause は自動再生で段に留まる長さ
MOTION_RANGE = (0.3, 3.0)
PLAIN = BR.Brand("#1c4fd6")          # ブランドも、テイストの既定の色も無いとき


@dataclass
class Taste:
    name: str
    dir: Path
    css: str
    limits: dict
    fonts: list
    image_style: str
    brand: BR.Brand
    colors: dict                                  # 役割の色の一式 {--bg: #…}
    notes: list = field(default_factory=list)     # ブランドの色について知らせること
    motion: dict = field(default_factory=lambda: dict(MOTION))


def bundled() -> list[str]:
    return sorted(p.name for p in ROOT.iterdir() if (p / "taste.css").is_file()) if ROOT.is_dir() else []


def var_of(css: str, name: str) -> str | None:
    m = re.findall(rf"(?<![\w-]){re.escape(name)}\s*:\s*([^;}}]+)", css)
    return m[-1].strip() if m else None


def _colors(css: str, meta: dict, name: str, brand: BR.Brand | None) -> tuple[BR.Brand, dict, list[str]]:
    """(使ったブランド, 役割の色の一式, 知らせること)。"""
    exprs = meta.get("colors") or {}
    if not isinstance(exprs, dict) or not all(k in P.ROLES and isinstance(v, str) and P.EXPR.fullmatch(v.strip()) for k, v in exprs.items()):
        raise DeckError(f"taste.json の colors が使えない（{name}）。役割（{' '.join(P.ROLES)}）→ 式（#rrggbb・brand・accent・ground・pop・tone 明るさ 鮮やかさ・veil 割合）で書く")
    exprs = {k: v.strip() for k, v in exprs.items()}
    for r in ("--bg", "--ink"):                # ほかの色のもとになる色。まだ無い色からは作れない
        if exprs.get(r, "").split(" ")[0] in ("veil", "pop", "accent"):
            raise DeckError(f"taste.json の colors の {r} に「{exprs[r]}」は使えない（{name}）。#rrggbb・brand・ground・tone のどれかで書く")
    for r in P.ROLES + P.DERIVED:
        v = var_of(css, r)
        if v is None:
            continue
        if r in P.DERIVED:
            raise DeckError(f"taste.css に {r} は書けない（{name}。読めるかを確かめて、エンジンが計算で作る色）")
        if not P.HEX.fullmatch(v):
            raise DeckError(f"taste.css の {r} は #rrggbb で書く（{name}。ブランドの色から作るなら、taste.json の colors に式で書く）")
        exprs[r] = v
    given = brand
    if brand is None:
        d = meta.get("default_brand")
        brand = BR.load(d, Path()) if d else BR.Brand(exprs["--key"]) if P.HEX.fullmatch(exprs.get("--key", "")) else PLAIN
    colors, notes = P.derive(exprs, brand.primary, brand.accent, brand.primary_ground)
    if given and P.HEX.fullmatch(exprs.get("--key", "")):
        notes.insert(0, f"テイスト「{name}」は主役の色を {exprs['--key']} に決めているので、ブランドの色 {brand.primary} を図形や字に使っていない")
    return brand, colors, notes


def _font(brand: BR.Brand, css: str, fonts: list) -> tuple[str, list, list[str]]:
    """ブランドの字体。テイストが使う太さのファイルが全部そろうときだけ採る。(足す CSS, 字体の列, 知らせること)"""
    fam = brand.font
    same = fam and all(re.match(rf"""\s*["']?{re.escape(fam)}["']?\s*(,|$)""", var_of(css, v)) for v in ("--font-head", "--font-body"))
    if not fam or (same and not brand.font_files):
        return "", fonts, []
    cfg = PL.load_config(SKILL)
    faces, lack = [], []
    for w in sorted({400, 700} | {int(f.get("weight", 400)) for f in fonts}):
        own = brand.font_files.get("bold" if w >= 600 else "regular")
        face = {"family": fam, "weight": w, **({"path": own} if own else {})}
        faces.append(face)
        if F.find(face, ROOT, cfg) is None:
            lack.append(str(w))
    if lack:
        return "", fonts, [f"ブランドの字体 {fam} は、太さ {'・'.join(lack)} のファイルが無いので使わず、テイストの字体のままにした（設定の fonts か、ブランドの font_files に書く）"]
    fonts = [f for f in fonts if f["family"] != fam] + faces             # 同じ名前なら、ブランドのファイルに差し替える
    return "" if same else ";".join(f'{v}:"{fam}",{var_of(css, v)}' for v in ("--font-head", "--font-body")), fonts, []


def load(name: str | None, root: Path, brand=None) -> Taste:
    """brand は BR.load に渡せる形（None・色・YAML のパス・辞書）か、読み終えた Brand。"""
    brand = brand if isinstance(brand, BR.Brand) else BR.load(brand, root)
    name = name or DEFAULT_TASTE
    if "/" in name or "\\" in name or name.startswith("."):
        d = Path(name).expanduser()
        d = (d if d.is_absolute() else root / d).resolve()
    else:
        d = ROOT / name
        if not d.is_dir():
            raise DeckError(f"テイスト「{name}」は無い（同梱: {' / '.join(bundled())}。持ち込みは ./フォルダ のように書く）")
    if not (d / "taste.css").is_file():
        raise DeckError(f"テイストのフォルダに taste.css が無い: {name}")
    css = (d / "taste.css").read_text(encoding="utf-8")
    meta = {}
    if (d / "taste.json").is_file():
        try:
            meta = json.loads((d / "taste.json").read_text(encoding="utf-8"))
        except ValueError as e:
            raise DeckError(f"taste.json が読めない（{name}）: {e}")
        if not isinstance(meta, dict):
            raise DeckError(f"taste.json は {{colors, limits, fonts, image_style, motion}} で書く（{name}）")
    lack = [v for v in VARS if var_of(css, v) is None]
    if lack:
        raise DeckError(f"テイスト「{name}」に無い変数: {' '.join(lack)}（同梱の taste.css を写して直す）")
    limits = dict(LIMITS)
    for k, v in (meta.get("limits") or {}).items():
        if k not in LIMITS or not isinstance(v, (int, float)) or isinstance(v, bool) or v <= 0:
            raise DeckError(f"taste.json の limits.{k} が使えない（{name}。{' / '.join(LIMITS)} を正の数で）")
        limits[k] = v
    motion = dict(MOTION)
    given = meta.get("motion", {})
    if not isinstance(given, dict) or not all(k in MOTION and isinstance(v, (int, float)) and not isinstance(v, bool) and MOTION_RANGE[0] <= v <= MOTION_RANGE[1] for k, v in given.items()):
        raise DeckError(f"taste.json の motion が使えない（{name}）。{{move: 動きの長さの倍率, pause: 段の間の倍率}} を {MOTION_RANGE[0]} から {MOTION_RANGE[1]} の数で書く")
    motion.update(given)
    fonts = meta.get("fonts") or []
    if not isinstance(fonts, list) or not all(isinstance(f, dict) and isinstance(f.get("family"), str) and re.fullmatch(r"[^\"'\\;{}<>]+", f["family"])
                                              and isinstance(f.get("weight", 400), int) for f in fonts):
        raise DeckError(f"taste.json の fonts は [{{family, weight, file}}] で書く（{name}）")
    fonts = [dict(f) for f in fonts]
    brand, colors, notes = _colors(css, meta, name, brand)
    font_css, fonts, font_notes = _font(brand, css, fonts)
    css += "\n:root{" + ";".join(f"{k}:{v}" for k, v in colors.items()) + (f";{font_css}" if font_css else "") + "}\n"
    return Taste(name if d.parent == ROOT else d.name, d, css, limits, fonts, str(meta.get("image_style") or ""), brand, colors, [*brand.notes, *notes, *font_notes], motion)


def taste_line(name: str) -> str:
    """taste.md の最初の文（見出しを除く）。"""
    f = ROOT / name / "taste.md"
    lines = [ln.strip() for ln in (f.read_text(encoding="utf-8").splitlines() if f.is_file() else [])]
    return re.sub(r"^-\s*\*\*場面\*\*\s*[:：]\s*", "", next((ln for ln in lines if ln and not ln.startswith("#")), ""))
