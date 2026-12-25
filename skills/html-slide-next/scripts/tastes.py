"""テイスト（tastes/<名前>/ の taste.css・taste.json・taste.md）とブランドの上書き（ADR 0004）。

- 名前は同梱のもの、パス（/ か . を含む）は持ち込みのフォルダ（deck.json のあるフォルダから）
- 上書き（brand）: primary → --key・accent → --accent・ink → --ink と、theme（今のエンジンの themes/*.yaml の形）の
  background・ink・primary・accent・muted・surface・font。主役の色を変えたら、その上に載せる字の色（--on-key）も選び直す
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from deckio import DEFAULT_TASTE, DeckError

ROOT = Path(__file__).resolve().parent.parent / "tastes"
# テイストが必ず決める変数（役割の名前）
VARS = ("--bg", "--ink", "--sub", "--surface", "--key", "--on-key", "--accent", "--rule-color", "--hair-color",
        "--font-head", "--font-body", "--font-num", "--weight-head", "--weight-num", "--track-head", "--leading",
        "--t-giant", "--t-cover", "--t-figure", "--t-head", "--t-lead", "--t-body", "--t-note",
        "--pad-x", "--pad-top", "--pad-bottom", "--gap", "--space-1", "--space-2", "--space-3", "--space-4",
        "--rule", "--hair", "--radius", "--line", "--line-strong")
LIMITS = {"min_text": 24, "min_note": 18, "max_chars": 320, "safe": 40, "contrast": 4.5, "contrast_large": 3.0,
          "large": 36, "large_bold": 28, "line_contrast": 1.5}
HEX = re.compile(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})")
THEME = {"background": "--bg", "ink": "--ink", "primary": "--key", "accent": "--accent", "muted": "--sub", "surface": "--surface"}


@dataclass
class Taste:
    name: str
    dir: Path
    css: str
    limits: dict
    fonts: list
    image_style: str
    brand: dict


def bundled() -> list[str]:
    return sorted(p.name for p in ROOT.iterdir() if (p / "taste.css").is_file()) if ROOT.is_dir() else []


def _lum(hexstr: str) -> float:
    h = hexstr.lstrip("#")
    h = "".join(c * 2 for c in h) if len(h) == 3 else h
    ch = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    r, g, b = (v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in ch)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _ratio(a: str, b: str) -> float:
    x, y = sorted((_lum(a), _lum(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def var_of(css: str, name: str) -> str | None:
    m = re.findall(rf"(?<![\w-]){re.escape(name)}\s*:\s*([^;}}]+)", css)
    return m[-1].strip() if m else None


def _color(v, what: str) -> str:
    if not isinstance(v, str) or not HEX.fullmatch(v.strip()):
        raise DeckError(f"{what} は #rrggbb で書く（{v!r}）")
    return v.strip()


def _brand(brand: dict, root: Path) -> dict:
    """上書きする変数 {--key: 色, …}。theme の YAML を先に当て、直に書いた色が勝つ。"""
    out = {}
    extra = sorted(set(brand) - {"primary", "accent", "ink", "theme"})
    if extra:
        raise DeckError(f"brand に知らないキー: {', '.join(extra)}（使えるのは primary・accent・ink・theme）")
    theme = brand.get("theme")
    if theme:
        import yaml
        p = Path(str(theme)).expanduser()
        p = p if p.is_absolute() else root / p
        if not p.is_file():
            raise DeckError(f"brand.theme のファイルが無い: {theme}")
        try:
            raw = yaml.safe_load(p.read_text(encoding="utf-8"))
        except yaml.YAMLError as e:
            raise DeckError(f"brand.theme が読めない: {e}")
        if not isinstance(raw, dict):
            raise DeckError("brand.theme は background・ink・primary などのキーで書いた YAML")
        for k, var in THEME.items():
            if raw.get(k):
                out[var] = _color(raw[k], f"brand.theme の {k}")
        if raw.get("primary") and not raw.get("accent"):
            out["--accent"] = out["--key"]
        if isinstance(raw.get("font"), str) and re.fullmatch(r"[^\"'\\;{}<>]+", raw["font"]):
            out["font"] = raw["font"].strip()
    for k in ("primary", "accent", "ink"):
        if brand.get(k):
            out[THEME[k]] = _color(brand[k], f"brand.{k}")
    return out


def load(name: str | None, root: Path, brand: dict | None = None) -> Taste:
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
            raise DeckError(f"taste.json は {{limits, fonts, image_style}} で書く（{name}）")
    lack = [v for v in VARS if var_of(css, v) is None]
    if lack:
        raise DeckError(f"テイスト「{name}」に無い変数: {' '.join(lack)}（同梱の taste.css を写して直す）")
    limits = dict(LIMITS)
    for k, v in (meta.get("limits") or {}).items():
        if k not in LIMITS or not isinstance(v, (int, float)) or isinstance(v, bool) or v <= 0:
            raise DeckError(f"taste.json の limits.{k} が使えない（{name}。{' / '.join(LIMITS)} を正の数で）")
        limits[k] = v
    fonts = meta.get("fonts") or []
    if not isinstance(fonts, list) or not all(isinstance(f, dict) and isinstance(f.get("family"), str) and re.fullmatch(r"[^\"'\\;{}<>]+", f["family"])
                                              and isinstance(f.get("weight", 400), int) for f in fonts):
        raise DeckError(f"taste.json の fonts は [{{family, weight, file}}] で書く（{name}）")
    fonts = [dict(f) for f in fonts]
    over = _brand(brand or {}, root)
    font = over.pop("font", None)
    if font:
        for v in ("--font-head", "--font-body"):
            over[v] = f'"{font}",{var_of(css, v)}'
        for w in (400, 700):
            if not any(f["family"] == font and f.get("weight", 400) == w for f in fonts):
                fonts.append({"family": font, "weight": w})
    if "--key" in over:
        cands = [c for c in (var_of(css, "--on-key"), over.get("--bg") or var_of(css, "--bg"), over.get("--ink") or var_of(css, "--ink"), "#ffffff", "#111111")
                 if c and HEX.fullmatch(c)]
        over["--on-key"] = next((c for c in cands if _ratio(c, over["--key"]) >= 4.5), max(cands, key=lambda c: _ratio(c, over["--key"])))
    if over:
        css += "\n:root{" + ";".join(f"{k}:{v}" for k, v in over.items()) + "}\n"
    return Taste(name if d.parent == ROOT else d.name, d, css, limits, fonts, str(meta.get("image_style") or ""), over)
