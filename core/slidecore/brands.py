"""ブランド（何色か・ロゴ・字体）を読む（ADR 0008）。色をどこに使うかはテイスト、役割の色の計算は palette.py。

deck.json の brand か、--brand で渡す:
- 1 色か 2 色: "#1c4fd6"・"#1c4fd6,#f5a623"（主役・差し色）
- YAML のパス: ほかのエンジンのテーマ（themes/*.yaml）もそのまま読める。読み替えは ALIAS の 1 か所だけ
- deck.json に直に: {"primary": "#…", "accent": "#…", "logo": "…", "logo_white": "…", "font": "…", "primary_ground": false}
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from . import palette as P
from .deckio import DeckError

KEYS = ("primary", "accent", "logo", "logo_white", "font", "font_files", "primary_ground")
ALIAS = {"base": "primary"}                                     # 動画のテーマの名前 → ここの名前
# ほかのエンジンのテーマにあって、ここでは使わないキー（色の配分はテイストが決める。動画だけの飾りも使わない）
UNUSED = {"background", "ink", "muted", "surface", "pen", "ok", "chapter", "board_style", "sky", "particles", "transition"}
LABEL = {"name", "title", "description", "label"}               # 名札。黙って読み飛ばす
FAMILY = re.compile(r"[^\"'\\;{}<>]+")
SHORT = re.compile(r"\s*(#[0-9a-fA-F]+)\s*(?:[,、 ]\s*(#[0-9a-fA-F]+)\s*)?")


@dataclass
class Brand:
    primary: str
    accent: str | None = None
    logo: str | None = None
    logo_white: str | None = None
    font: str | None = None
    font_files: dict = field(default_factory=dict)              # {"regular": パス, "bold": パス}
    primary_ground: bool = True                                 # False: 主役の色で全面を覆わない決まり
    notes: list = field(default_factory=list)


def _color(v, what: str) -> str:
    if not isinstance(v, str) or not P.HEX.fullmatch(v.strip()):
        raise DeckError(f"{what} は #rrggbb で書く（{v!r}）")
    v = v.strip().lower()
    return v if len(v) == 7 else "#" + "".join(c * 2 for c in v[1:])


def _file(v, base: Path, what: str) -> str:
    if not isinstance(v, str) or not v.strip():
        raise DeckError(f"{what} はファイルのパスで書く（{v!r}）")
    p = Path(v.strip()).expanduser()
    return str((p if p.is_absolute() else base / p).resolve())


def load(spec, root: Path) -> Brand | None:
    """spec は None・1〜2 色の文字・YAML のパス・辞書。パスは root（YAML の中のパスは、その YAML のフォルダ）から。"""
    if spec is None or spec == "":
        return None
    if isinstance(spec, str):
        m = SHORT.fullmatch(spec)
        if m:
            return Brand(_color(m[1], "brand の主役の色"), _color(m[2], "brand の差し色") if m[2] else None)
        if spec.strip().startswith("#"):
            raise DeckError(f"brand の色は #rrggbb か、#rrggbb,#rrggbb（主役,差し色）で書く（{spec!r}）")
        f = Path(_file(spec, root, "brand"))
        if not f.is_file():
            raise DeckError(f"brand のファイルが無い: {spec}")
        import yaml
        try:
            raw = yaml.safe_load(f.read_text(encoding="utf-8"))
        except (yaml.YAMLError, UnicodeDecodeError) as e:
            raise DeckError(f"brand のファイルが読めない: {spec}（{e}）")
        return _of(raw, f.parent, f"brand（{f.name}）の ", loose=True)
    return _of(spec, root, "brand.", loose=False)


def _of(raw, base: Path, where: str, loose: bool) -> Brand:
    if not isinstance(raw, dict):
        raise DeckError(f"{where.rstrip('の. ')} は {{{', '.join(KEYS)}}} の形で書く（主役の色 primary は必須）")
    got, skipped = {}, []
    for k, v in raw.items():
        name = ALIAS.get(k, k)
        if name in KEYS:
            if name != k and name in raw:                       # 両方あれば、ここの名前が勝つ
                continue
            got[name] = v
        elif loose:
            skipped += [] if k in LABEL else [str(k)]
        else:
            raise DeckError(f"brand に知らないキー: {k}（使えるのは {'・'.join(KEYS)}。背景や字の色はテイストが決める）")
    if got.get("primary") is None:
        raise DeckError(f"{where}primary（主役の色）が無い")
    b = Brand(_color(got["primary"], f"{where}primary"))
    if got.get("accent") is not None:
        a = _color(got["accent"], f"{where}accent")
        b.accent = a if a != b.primary else None
    for k in ("logo", "logo_white"):
        if got.get(k) is not None:
            setattr(b, k, _file(got[k], base, f"{where}{k}"))
    if got.get("font") is not None:
        if not isinstance(got["font"], str) or not FAMILY.fullmatch(got["font"].strip() or '"'):
            raise DeckError(f"{where}font は字体の名前で書く（{got['font']!r}）")
        b.font = got["font"].strip()
    if got.get("font_files") is not None:
        ff = got["font_files"]
        if not isinstance(ff, dict) or set(ff) - {"regular", "bold"}:
            raise DeckError(f"{where}font_files は {{regular: パス, bold: パス}} で書く")
        b.font_files = {k: _file(v, base, f"{where}font_files.{k}") for k, v in ff.items() if v}
    if got.get("primary_ground") is not None:
        if not isinstance(got["primary_ground"], bool):
            raise DeckError(f"{where}primary_ground は true か false で書く（false: 主役の色で全面を覆わない）")
        b.primary_ground = got["primary_ground"]
    if skipped:
        known = [k for k in skipped if k in UNUSED]
        odd = [k for k in skipped if k not in UNUSED]
        if known:
            b.notes.append(f"ブランドのファイルの {'・'.join(known)} は使わない（背景や字の色はテイストが決める）")
        if odd:
            b.notes.append(f"ブランドのファイルに知らないキーがある: {'・'.join(odd)}（使えるのは {'・'.join(KEYS)}）")
    return b
