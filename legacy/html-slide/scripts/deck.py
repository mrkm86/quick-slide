#!/usr/bin/env python3
"""資料の台本（JSON）→ HTML。出す HTML は references/contract.md の決まりに沿う。

    python3 deck.py --script <json> --out <dir> [--theme <name|yaml>] [--mode talk|handout]

<dir>/deck.html と <dir>/assets/（台本の画像のコピー）を出す。台本の誤りは rc=2（DeckError）。
入口の html_slide.py からは build_html() を呼ぶ。台本の outline と role は読み飛ばす（ストーリーテンプレートはやめた・ADR 0004）。

- テーマ: --theme > 台本の theme > 設定の default_theme > default。名前は themes/<名前>.yaml、パスも書ける
- 字体: テーマの font（既定 Noto Sans JP）の名前で、設定（places.py の置き場の config.yaml）の fonts を引く。
  Noto Sans JP のファイルが分からなければ、游ゴシック（deck_types.DEFAULT_FONTS）で組み、警告に残す。テーマの font_files で直に差し替えもできる
- 色: テーマの background・ink・primary（と任意の差し色 accent）から、DADS のキーカラー（skills/dads/scripts/keycolors.py）の
  作り方で型が使う色を全部作り、文字は 4.5:1・図形と罫は 3:1 で検査する（足りなければ rc=2）
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import shutil
import sys

sys.dont_write_bytecode = True   # 置いた場所（配る物の中・ほかの環境からのリンク先）に __pycache__ を残さない
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(1, str(pathlib.Path(__file__).resolve().parents[3] / "core"))   # 共通の芯（slidecore）
# DADS のキーカラーの作り方（skills/dads）。エンジンは symlink 経由でも呼ばれるので、resolve() した位置から辿る
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3] / "skills" / "dads" / "scripts"))
from slidecore import cache as K  # noqa: E402
import keycolors as KC  # noqa: E402
import deck_palette as DP  # noqa: E402
import deck_style as DS  # noqa: E402
import deck_types as T  # noqa: E402
from slidecore import places as PL  # noqa: E402
from deck_types import DeckError  # noqa: E402,F401  （入口から deck.DeckError で引けるように）

SKILL = pathlib.Path(__file__).resolve().parent.parent
THEMES = SKILL / "themes"
TEMPLATE = SKILL / "templates" / "deck.html"
MODES = ("talk", "handout")
TRANSITIONS = ("fade", "none")
# 退役した切り替え（ADR 0023）。モーフ（変形）はブラウザの発表の画面で同じに再現できないため、外した。古い台本に書いてあれば fade として描き、警告する
RETIRED_TRANSITIONS = {"morph": "fade"}
TOP_KEYS = {"title", "theme", "mode", "footer", "page_numbers", "outline", "slides"}
THEME_KEYS = {"background", "ink", "primary", "accent", "muted", "surface", "font", "font_files"}
DEFAULT_FONT, FALLBACK_FONT = "Noto Sans JP", "Yu Gothic"   # 既定の字体（DADS）と、そのファイルが無いときの字体（ADR 0020）
CLICK = "［クリック］"

# ロゴ（--logo）: 右下の枠に、縦横比を保って収める（縮めるだけ・引き伸ばさない）。枠の寸法は quick-slide の
# placement.py の既定（1920×1080 で 329×44）と同じ。縦は下の文字の行の中心にそろえ、右は本文の余白（120px）にそろえる
LOGO_BOX_W, LOGO_BOX_H = 329, 44
LOGO_RIGHT = 120
LOGO_MID_Y = 1008 + 22 * 1.5 / 2      # .footer・.pageno の行の中心（templates/deck.html）
LOGO_GAP = 28                         # ロゴと下の文字の間
FOOTER_LEFT, FOOTER_END = 120, 1416   # 下の文字（.footer）の左端と右端
FOOTER_END_WITH_NO = 912              # ページ番号（中央下・900〜1020px）を出すときの下の文字の右端（番号の左 48px まで）
LOGO_MIN_SIDE = 30                    # 短辺がこれ未満なら小さいと警告する（quick-slide の small_logo と同じ 2.8%）
LOGO_EXT = {".png", ".jpg", ".jpeg"}
LOGO_TOP_MID_Y = 46                   # 右上に置くときの縦の中心（44px のロゴが 24〜68px。見出しの .head は 80px から）
# --logo-position: 指定した角を先に試し、ふさがっていれば次へ（ADR 0008）。上下をまたいで逃がすのは右上 → 右下だけ
# （右の列は変わらない）。左上は選べない
LOGO_POSITIONS = {
    "bottom-right": ("bottom-right", "bottom-left"),
    "bottom-left": ("bottom-left", "bottom-right"),
    "top-right": ("top-right", "bottom-right"),
}
LOGO_KEEP = {"bottom-right": "", "bottom-left": "-left", "top-right": "-top"}   # 角ごとに別の名前（同じ名前だとモーフで滑る）
# 透かし（--watermark）: 全ページの中央下の端に、Gray-536 で（ADR 0009・0020）。
# 数字は image-slide の layout.py と同じ（image-slide の tests が見比べる）。下の文字の行（1008〜1041px）とは重ならない
WATERMARK_PX = 16                     # 文字の大きさ（1080 の 1.5%）
WATERMARK_COLOR = "#767676"           # Gray-536（DADS・白の地で 4.54:1）。地が白でなければ palette が濃くする（--faint）。写真の上は測らない
WATERMARK_BOTTOM = 13                 # 文字のベースラインから画面の下端まで（1080 の 1.2%）
WATERMARK_TOP = 1048                  # .watermark の箱の上端（templates/deck.html）。16px・行高 170% の箱で、ベースラインは下端の約 12px 上（Chrome で実測）


# --- 色 ----------------------------------------------------------------------------

def _hex(v, what) -> str:
    s = str(v).strip().strip("'\"").lower()
    if len(s) != 7 or s[0] != "#" or any(c not in "0123456789abcdef" for c in s[1:]):
        raise DeckError(f"テーマの {what} は #rrggbb で書く: {v!r}")
    return s


# 色の役の作り方の正本は deck_palette.py（ほかの道具からも同じ色を出せるように分けた）。ここでは名前を引き継ぐ
from deck_palette import (GRAY_SURFACE, INK, MUTED, RULE, RULE_WEAK, SEMANTIC, TEXT_GROUNDS,  # noqa: E402,F401
                          _darken, _rgb, _to_hex, contrast_problems, mix, ratio)


def palette(t: dict) -> dict:
    """テーマの色（地・文字・主役の色 primary・差し色 accent。任意で muted・surface）から型が使う色を作る（DADS・ADR 0020）。

    色は2つの系統。どちらも同じ作り方で役を持つ:
      primary … 骨格（小見出し・番号・章扉・矢羽根・印・連絡先・主張の全面）。ブランドの主役の色
      accent  … 差し色（台本の *語*・accent: true の項目・強調する棒と線・表の強調する列）。書かなければ primary と同じ
    役（primary を例に。accent も同じ名前で accent-…）:
      primary         … 文字にも使う色。地・surface・淡い地の全部の上で 4.5:1（テーマの色の色相のまま、明度だけを動かす）
      primary-text    … primary と同じ値（文字に使う印）
      primary-strong  … 文字を載せる面（章扉・番号の丸・連絡先）。on-primary がその上の文字（白か、読める方）
      primary-mark    … 意味のある図形・線・棒・印。地と surface と淡い地の上で 3:1
      primary-decor   … 純粋な飾りの面（上の帯・表紙の図形）だけ
      primary-soft    … 淡い地（強めた目次の行）。tint と同じ。accent-soft は強調する箱・表の列の地
      primary-on-dark … 写真の上（暗幕の地）の色。4.5:1。primary-on-light … 明るい幕（全面の表紙・章扉の light）の上の色。4.5:1
    共通:
      ink（Gray-800）・muted（Gray-600）・faint（Gray-536。透かし）・surface（Gray-50）
      rule … 罫・枠・軸（Gray-536）。rule-weak … 白の地の上だけの罫（Gray-420。白でなければ rule と同じ）。bar … 強めない棒
      success-1 … warning-orange-2 … 意味の色（DADS の値。白い面の上だけ）
    """
    bg, ink = t["background"], t["ink"]
    white = "#ffffff"
    try:
        base = DP.base_palette(t)
    except ValueError as e:
        raise DeckError(str(e)) from e
    # 並びは前と同じ（CSS 変数の並び＝出す HTML を変えない）: 共通 → 主役の色の役 → 差し色の役 → 幕 → 意味の色
    p = {k: v for k, v in base.items() if k not in DP.SEMANTIC and not k.startswith(("primary", "accent", "on-"))}
    p["primary-soft"], p["accent-soft"] = base["primary-soft"], base["accent-soft"]
    p["on-deep"] = base["on-deep"]
    pk = {"key": base["primary"], "deco": base["primary-decor"]}
    ak = {"key": base["accent"], "deco": base["accent-decor"]}
    # 写真の上（暗幕の地）: 色を白に寄せて、一番薄い暗幕を白い写真に重ねた地で 4.5 を越える一番濃い色
    thin = mix(ink, min(T.OVERLAYS.values()), white)
    for name, k in (("primary", pk), ("accent", ak)):
        for role in (name, f"{name}-text", f"{name}-mark", f"{name}-decor", f"{name}-strong", f"on-{name}", f"{name}-fill", f"on-{name}-fill"):
            p[role] = base[role]
        p[f"{name}-on-dark"] = next((c for c in (mix(k["deco"], 1 - n / 40, white) for n in range(41)) if ratio(c, thin) >= 4.5), white)
    r, g, b = (int(p["ink"][i:i + 2], 16) for i in (1, 3, 5))
    p["scrim"] = f"rgba({r}, {g}, {b}, {T.SCRIM_ALPHA})"      # 全面写真の上の文字の地
    p["scrim-0"] = f"rgba({r}, {g}, {b}, 0)"                  # 暗幕のグラデーションの透明な端
    p["scrim-quote"] = f"rgba({r}, {g}, {b}, {T.QUOTE_ALPHA})"  # 全面の写真に重ねる引用の暗幕
    vr, vg, vb = (int(bg[i:i + 2], 16) for i in (1, 3, 5))
    p["veil"] = f"rgba({vr}, {vg}, {vb}, {T.HERO_VEIL})"      # 全面の表紙の題の下の幕（背景の色）
    p["veil-0"] = f"rgba({vr}, {vg}, {vb}, 0)"
    # 明るい幕の上（黒い写真に幕を重ねた地）で 4.5:1 になるまで暗くした色。幕の上のラベル・番号・強調の語に使う
    veil_ground = mix(bg, T.HERO_VEIL, "#000000")
    for name, k in (("primary", pk), ("accent", ak)):
        p[f"{name}-on-light"] = _darken(k["key"], [veil_ground], 4.5)
    p.update(DP.SEMANTIC)
    return p


def overlay_problems(p: dict, used: dict) -> list[str]:
    """写真の上の文字の幕のうち、台本で使ったもの（used: 名前 → 枚目）だけを検査する。文字は全部 4.5（DADS）。

    暗い幕（ink の半透明）は一番明るい（白い）写真に、明るい幕（背景の色の半透明）は一番暗い（黒い）写真に重ねた色を地とする。
    濃さは型ごとに T.OVERLAYS・T.LIGHT_OVERLAYS（グラデーションなら文字がある範囲での最小）
    """
    bad = []
    for name, no in used.items():
        if name in T.OVERLAYS:
            alpha = T.OVERLAYS[name]
            ground = mix(p["ink"], alpha, "#ffffff")
            for fg, val in (("白の文字", "#ffffff"), ("主役の色（primary-on-dark）", p["primary-on-dark"]),
                            ("差し色（accent-on-dark）", p["accent-on-dark"])):
                r = ratio(val, ground)
                if r < 4.5 - 1e-9:
                    bad.append(f"{no}枚目 {name}の{fg}（{val}）× 暗幕（ink を {alpha} で白い写真に重ねた {ground}）のコントラスト {r:.2f} が 4.5 未満")
        if name in T.LIGHT_OVERLAYS:
            alpha = T.LIGHT_OVERLAYS[name]
            ground = mix(p["bg"], alpha, "#000000")
            for fg in ("ink", "primary-on-light", "accent-on-light"):   # 幕の上では副題・日付も ink で書く（muted は使わない）。ラベル・番号・強調の語は幕の上用の色
                r = ratio(p[fg], ground)
                if r < 4.5 - 1e-9:
                    bad.append(f"{no}枚目 {name}の {fg}（{p[fg]}）× 幕（背景の色を {alpha} で黒い写真に重ねた {ground}）のコントラスト {r:.2f} が 4.5 未満")
    return bad


# --- 設定とテーマ ------------------------------------------------------------------

def load_config() -> dict:
    return PL.load_config("html-slide")


def resolve_theme(spec, script_dir: pathlib.Path, cfg: dict) -> pathlib.Path:
    name = str(spec or cfg.get("default_theme") or "default")
    if "/" in name or name.endswith((".yaml", ".yml")):
        p = pathlib.Path(name).expanduser()
        path = p if p.is_absolute() else (script_dir / p)
    else:
        path = THEMES / f"{name}.yaml"
    if not path.is_file():
        have = ", ".join(sorted(x.stem for x in THEMES.glob("*.yaml")))
        raise DeckError(f"テーマが無い: {name}（あるのは {have}）")
    return path.resolve()


def load_theme(path: pathlib.Path) -> dict:
    import yaml
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise DeckError(f"{path}: テーマが辞書ではない")
    extra = sorted(set(raw) - THEME_KEYS)
    if extra:
        raise DeckError(f"{path}: テーマに知らないキー: {', '.join(extra)}（使えるのは {', '.join(sorted(THEME_KEYS))}）")
    t = {"name": path.stem, "font": str(raw.get("font") or DEFAULT_FONT), "font_files": raw.get("font_files")}
    if any(c in t["font"] for c in '"\\<>;{}'):
        raise DeckError(f"{path}: font の名前に使えない文字がある（CSS にそのまま入るため）: {t['font']}")
    if "accent" in raw and "primary" not in raw:
        raise DeckError(f"{path}: テーマの主役の色は primary に名前が変わった（accent は差し色・任意）。accent: を primary: に書き換える")
    for k in ("background", "ink", "primary"):
        if k not in raw:
            raise DeckError(f"{path}: テーマに {k} が無い")
        t[k] = _hex(raw[k], k)
    for k in ("accent", "muted", "surface"):
        if raw.get(k):
            t[k] = _hex(raw[k], k)
    return t


def _font_pair(ff, who: str) -> dict:
    if not isinstance(ff, dict) or not ff.get("regular"):
        raise DeckError(f"字体 {who} の指定は regular と bold のパスで書く")
    reg = str(pathlib.Path(ff["regular"]).expanduser())
    bold = str(pathlib.Path(ff.get("bold") or ff["regular"]).expanduser())
    return {"regular": reg, "bold": bold}


def resolve_font(theme: dict, cfg: dict) -> tuple[str, dict, str | None]:
    """組む字体 (名前, 測る字体ファイル {regular, bold}, 警告)。テーマの font_files > 設定の fonts[字体名] > 既定。

    既定の Noto Sans JP のファイルが分からない（設定に無い・ファイルが無い）ときは、游ゴシック（設定の fonts か
    deck_types.DEFAULT_FONTS）に落として警告する（ADR 0020）。ほかの字体は、ファイルが分からなければ rc=2。
    """
    name = theme["font"]
    ff = theme.get("font_files") or (cfg.get("fonts") or {}).get(name)
    if ff is not None:
        files = _font_pair(ff, name)
        if name != DEFAULT_FONT or all(pathlib.Path(v).is_file() for v in files.values()):
            return name, files, None
    elif name == FALLBACK_FONT:
        return name, _font_pair(T.DEFAULT_FONTS, name), None
    elif name != DEFAULT_FONT:
        raise DeckError(f"字体 {name} のファイルが分からない（設定の fonts か テーマの font_files に書く）")
    yu = (cfg.get("fonts") or {}).get(FALLBACK_FONT) or T.DEFAULT_FONTS
    return FALLBACK_FONT, _font_pair(yu, FALLBACK_FONT), (
        f"字体 {DEFAULT_FONT} のファイルが分からないので、{FALLBACK_FONT} で組んだ（設定の fonts に {DEFAULT_FONT} の regular と bold を書けば使う）")


def _metric_overrides(path: str) -> str:
    """@font-face の ascent-override・descent-override。字体の上下の幅（ascent＋descent）を 1em に縮め、ベースラインは動かさない。

    Noto Sans JP は 1.448em あり、行高 1.0〜1.4 の箱では文字の領域が行の箱からはみ出して見え（scrollHeight）、
    描き出し係の「文字のはみ出し」の検査が止まる。ベースラインの位置（行高の半分＋(ascent−descent)/2）を保ったまま
    領域を 1em にすれば、見た目は変わらずに、行高 1.0 以上の箱に収まる（ADR 0020）。
    """
    try:
        from PIL import ImageFont
        asc, desc = ImageFont.truetype(path, 1000, index=0).getmetrics()
    except Exception:
        return ""
    if asc + desc <= 1000:
        return ""
    half = (asc - desc) / 2000                       # ベースラインの、領域の中心からのずれ（em）
    return (f" ascent-override: {(0.5 + half) * 100:.2f}%; descent-override: {(0.5 - half) * 100:.2f}%; line-gap-override: 0%;")


def font_faces(family: str, files: dict) -> str:
    def url(p):
        # Windows の C:\… も file:///C:/… にする（"file://" ＋ quote だと file://C%3A%5C… になり、Chrome が読めない。N29）
        return pathlib.Path(p).absolute().as_uri()
    return (f'@font-face {{ font-family: "{family}"; font-weight: 400; src: url("{url(files["regular"])}");{_metric_overrides(files["regular"])} }}\n'
            f'      @font-face {{ font-family: "{family}"; font-weight: 700; src: url("{url(files["bold"])}");{_metric_overrides(files["bold"])} }}')


# --- 台本 --------------------------------------------------------------------------

def load_script(path: pathlib.Path) -> dict:
    try:
        sc = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise DeckError(f"台本が無い: {path}")
    except json.JSONDecodeError as e:
        raise DeckError(f"台本の JSON が読めない: {path}（{e}）")
    if not isinstance(sc, dict):
        raise DeckError("台本の一番外はオブジェクト（title・slides …）で書く")
    extra = sorted(set(sc) - TOP_KEYS)
    if extra:
        raise DeckError(f"台本の一番外に知らないキー: {', '.join(extra)}（使えるのは {', '.join(sorted(TOP_KEYS))}）")
    if not isinstance(sc.get("slides"), list) or not sc["slides"]:
        raise DeckError("slides が無い（1枚以上の配列）")
    mode = sc.get("mode", "talk")
    if mode not in MODES:
        raise DeckError(f"mode は talk か handout（{mode!r}）")
    return sc


def talk_lines(no, spec, clicks) -> list[str]:
    """talk を照合する: 数 − 1 = 段の数。省いたら段の数ぶんの空。"""
    talk = spec.get("talk")
    if talk is None:
        return [""] * (clicks + 1)
    if isinstance(talk, str):
        talk = [talk]
    if not isinstance(talk, list) or not all(isinstance(x, str) for x in talk):
        raise DeckError(f"{no}枚目（{spec.get('type')}）: talk は文字の配列で書く")
    if len(talk) != clicks + 1:
        raise DeckError(f"{no}枚目（{spec.get('type')}）: talk が {len(talk)} 個。この型の動きはクリック {clicks} 回なので "
                        f"{clicks + 1} 個（画面に入ったとき1つ＋クリックごとに1つ）にする"
                        + ("" if clicks else "（動きを付けたくなければ steps: false で全部を自動にできる）"))
    return talk


def logo_geometry(w: int, h: int) -> dict:
    """ロゴの原本の寸法 → 置く位置と大きさ {"x", "y", "w", "h", "scale", "warning"}。

    scale = min(1, 枠の幅/w, 枠の高さ/h)。枠より小さい原本は原寸のまま（にじむので引き伸ばさない）。
    """
    if w <= 0 or h <= 0:
        raise DeckError(f"ロゴの画像の大きさが読めない（{w}×{h}）")
    scale = min(1.0, LOGO_BOX_W / w, LOGO_BOX_H / h)
    lw, lh = max(1, round(w * scale)), max(1, round(h * scale))
    x, y = 1920 - LOGO_RIGHT - lw, round(LOGO_MID_Y - lh / 2)
    warning = None
    if min(lw, lh) < LOGO_MIN_SIDE:
        why = ("原本が小さい（引き伸ばすとにじむので原寸のまま）" if scale == 1.0 and (w < LOGO_BOX_W and h < LOGO_BOX_H)
               else f"枠 {LOGO_BOX_W}×{LOGO_BOX_H} に縦横比を保って収めたため")
        warning = f"ロゴが {lw}×{lh}px と小さい（{why}）。横長のロゴか、大きい原本があればそちらを使う"
    return {"x": x, "y": y, "w": lw, "h": lh, "scale": scale, "warning": warning}


LOGO_CONTRAST = 3.0       # ロゴと下の地のコントラスト比がこれ未満なら、読めないとみなす（image-slide の layout.LOGO_CONTRAST と同じ）
LOGO_STICKER_PAD = 12     # 読めない所に敷く地（ステッカー）の、ロゴの周りの余白（image-slide と同じ）
LOGO_STICKER_RADIUS = 8   # ステッカーの角


def _lum(rgb) -> float:
    """相対輝度（WCAG）。rgb は 0〜255。"""
    def ch(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(v) for v in rgb[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _logo_lum(im) -> float:
    """ロゴの明るさ（不透明な画素の相対輝度の中央値。image-slide の compose._logo_lum と同じ測り方）。"""
    import statistics
    small = im.convert("RGBA")
    small.thumbnail((200, 200))
    data = list(small.getdata())
    # 不透明な画素で測る。全部が半透明のロゴ（薄い線など）は、描かれている画素（不透明度 0 より上）で測る
    # （透明な画素の色＝たいてい黒を数えると、白い線のロゴが「暗いロゴ」になり、白い地を敷いて線が消える）
    px = [p for p in data if p[3] > 200] or [p for p in data if p[3] > 0] or data
    return statistics.median(_lum(p) for p in px)


LOGO_OPAQUE_SHARE = 0.02   # 内側の透けている画素（不透明度が 200 以下）がこの割合に満たない画像は、自分の地を持つロゴとみなす


def _see_through_share(alpha) -> float:
    """余白を切った範囲の内側のうち、透けている画素の割合。字や印の間が透けるロゴは大きく、地を塗ったロゴはほぼ 0。

    外周（短い辺の 5%・2px 以上）は数えない。地を塗った画像の縁だけが半透明（縁をなめらかにした書き出し）でも、
    画像の形や解像度で割合が変わって扱いが切り替わらないようにする。"""
    w, h = alpha.size
    m = max(2, round(min(w, h) * 0.05))
    inner = alpha.crop((m, m, w - m, h - m)) if w > 2 * m and h > 2 * m else alpha
    hist = inner.histogram()
    return sum(hist[:201]) / max(1, sum(hist))


def _contrast(a: float, b: float) -> float:
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def logo_look(lum: float | None, white_lum: float | None, ground: str) -> dict:
    """その場所の地の色（ground・#rrggbb）の上で、ロゴをどう置くか。{"variant": normal|white, "plate": 敷く色, "sticker": bool}。

    1. ロゴが地の上で読める（LOGO_CONTRAST 以上）: そのまま。地は今までどおり、その場所の色（見えない）
    2. 読めず、白いロゴ（--logo-white）なら読める: 白いロゴに替える
    3. どちらも読めない: ロゴの周りに余白をとった地（ステッカー）を敷く。色は白 → 黒 の順に、ロゴが読める方
    """
    if lum is None:                                  # 透明な所の無いロゴは自分の地を持つ。そのまま置く
        return {"variant": "normal", "plate": ground, "sticker": False}
    g = _lum(_rgb255(ground))
    if _contrast(lum, g) >= LOGO_CONTRAST:
        return {"variant": "normal", "plate": ground, "sticker": False}
    if white_lum is not None and _contrast(white_lum, g) >= LOGO_CONTRAST:
        return {"variant": "white", "plate": ground, "sticker": False}
    plate = next((c for c in ("#ffffff", "#000000") if _contrast(lum, _lum(_rgb255(c))) >= LOGO_CONTRAST), "#ffffff")
    return {"variant": "normal", "plate": plate, "sticker": True}


def _rgb255(color: str) -> tuple:
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def load_logo(logo, white=None) -> tuple[pathlib.Path, dict] | tuple[None, None]:
    """ロゴのパスと置き方。透明な余白は切ってから枠に収める（geo["trim"] に切る範囲。切らなければ None）。

    geo["lum"] はロゴの明るさ。white（--logo-white。暗い地のための白いロゴ）があれば geo["white"] に {"path", "trim", "lum"}。
    白いロゴの縦横比（余白を切った後）がロゴと 2% を越えて違えば DeckError（同じ枠に置けない）。"""
    if not logo:
        if white:
            raise DeckError("白いロゴ（--logo-white）は、ロゴ（--logo）と一緒に渡す")
        return None, None

    def read(path, what):
        p = pathlib.Path(path).expanduser().resolve()
        if not p.is_file():
            raise DeckError(f"{what}の画像が無い: {p}")
        if p.suffix.lower() not in LOGO_EXT:
            raise DeckError(f"{what}は PNG か JPEG（{p.name}）")
        from PIL import Image
        with Image.open(p) as im:
            im.load()
            alpha = im.convert("RGBA").getchannel("A") if "A" in im.getbands() or im.mode == "P" else None
            box = alpha.getbbox() if alpha else None
            if alpha and box is None:
                raise DeckError(f"{what}の画像が全部透明（描かれているものが無い）: {p.name}")
            size = (box[2] - box[0], box[3] - box[1]) if box else im.size
            trim = list(box) if box and box != (0, 0, *im.size) else None
            # 透明な所の無い画像（JPEG・地を塗った PNG）は、自分の地を持つ。どの面の上でもそのまま読めるので、明るさは測らない（None）
            opaque = alpha is None or _see_through_share(alpha.crop(tuple(trim)) if trim else alpha) < LOGO_OPAQUE_SHARE
            return p, size, trim, None if opaque else _logo_lum(im.crop(tuple(trim)) if trim else im)

    p, size, trim, lum = read(logo, "ロゴ")
    geo = logo_geometry(*size)
    geo["trim"], geo["lum"], geo["white"] = trim, lum, None
    if white:
        wp, wsize, wtrim, wlum = read(white, "白いロゴ（--logo-white）")
        if abs(wsize[0] / wsize[1] - size[0] / size[1]) > 0.02 * size[0] / size[1]:
            raise DeckError(f"白いロゴ（--logo-white）の縦横比がロゴと違う（{wsize[0]}×{wsize[1]} と {size[0]}×{size[1]}）")
        geo["white"] = {"path": wp, "trim": wtrim, "lum": wlum}
    return p, geo


def logo_box(geo: dict, corner: str) -> tuple:
    """角ごとのロゴの枠 (x, y, w, h)。左下の x は -1（logo_ground.mjs が、そのページの左半分の文字の左端にそろえる）。"""
    w, h = geo["w"], geo["h"]
    if corner == "bottom-left":
        return (-1, geo["y"], w, h)
    if corner == "top-right":
        return (geo["x"], round(LOGO_TOP_MID_Y - h / 2), w, h)
    return (geo["x"], geo["y"], w, h)


def logo_parts(box: tuple, corner: str, name: str, plate: str, sticker: bool = False, pad: int | None = None) -> list[str]:
    """ロゴと、その後ろの地（ロゴと同じ大きさ・その場所の地の色）。PPTX では別々の部品になる。
    sticker は、ロゴが読めない地の上の地: ロゴの周りに LOGO_STICKER_PAD の余白をとり、角を丸める。"""
    x, y, w, h = box
    css = f'left: {x}px; top: {y}px; width: {w}px; height: {h}px;'
    k = LOGO_KEEP[corner]
    pad = (LOGO_STICKER_PAD if pad is None else pad) if sticker else 0
    # 余白をとれない所（pad 0）では角を丸めない（ロゴの四隅まで地で覆う）
    pcss = (f'left: {x - pad}px; top: {y - pad}px; width: {w + 2 * pad}px; height: {h + 2 * pad}px; border-radius: {LOGO_STICKER_RADIUS}px;'
            if sticker and pad else css)
    return [f'<div class="logo-plate" data-keep="logo-plate{k}" data-name="ロゴの地" style="background-color: {plate}; {pcss}"></div>',
            f'<img class="logo" data-keep="logo{k}" data-name="ロゴ" src="assets/{name}" alt="ロゴ" style="{css}" />']


LOGO_RING = 16          # 地の色を測る、ロゴの枠の周りの幅（px）
LOGO_GROUND_SHARE = 0.5 # 一番多い色がこれ未満なら、地がまだらと警告する


def fit_logo_plates(html_path, info) -> None:
    """組んだ HTML を Chrome で開き、ページごとにロゴの置き場と地を決めて、ロゴを書き入れる（--logo のときだけ）。

    - 置き場は --logo-position の順（LOGO_POSITIONS）に試す。写真・絵（<img>）か文字が枠にかかる所には置かない
      （右半分の写真の表紙は左下に・全面の写真は置かない）。下の文字とページ番号は測るときに隠し、ロゴに合わせて動かす
    - 左下なら下の文字をロゴの右へ寄せる。左下の x は、そのページの左半分の文字の左端（ページ番号は中央下なので動かさない）
    - 地は、その枠の周り（LOGO_RING px）で一番多い色（そのページのその場所の地の色）
    - 角ごとにロゴの名前を変える（!!logo・!!logo-left・!!logo-top）。同じ名前だと、モーフで別の角へ滑って動くため
    結果は info["logo"]["pages"] に {"no", "corner"（bottom-right・bottom-left・top-right）, "x", "plate"（色）} か {"no", "off": True} で残す。
    """
    import collections
    import subprocess
    import tempfile
    lg = info.get("logo")
    if not lg:
        return
    html_path = pathlib.Path(html_path)
    from slidecore import browser as B
    node, _ = B.node()
    if not node:
        raise DeckError(f"ロゴの置き場を調べるのに node が要る。{B.SETUP_HINT}")
    order = LOGO_POSITIONS[lg["position"]]
    boxes = [logo_box(lg, c) for c in order]
    with tempfile.TemporaryDirectory(prefix="html-slide-logo-") as tmp:
        r = subprocess.run([node, str(pathlib.Path(__file__).with_name("logo_ground.mjs")), str(html_path), tmp,
                            str(LOGO_RING), *(",".join(map(str, b)) for b in boxes)],
                           capture_output=True, text=True, timeout=600, env={**B.child_env(), "HTML_SLIDE_LOGO_PAD": str(LOGO_STICKER_PAD)}, encoding="utf-8")
        if r.returncode != 0:
            raise DeckError(f"ロゴの置き場を調べられなかった: {r.stderr.strip()[:300]}")
        hits = json.loads(r.stdout.strip().splitlines()[-1])["pages"]
        from PIL import Image
        choice = []
        for i, page in enumerate(hits):
            for k, (corner, h) in enumerate(zip(order, page)):
                if h["img"] or h["text"]:
                    continue
                with Image.open(pathlib.Path(tmp) / f"ground-{i + 1:02d}-{k}.png") as im:
                    px = list(im.convert("RGB").getdata())
                color, n = collections.Counter(px).most_common(1)[0]
                choice.append((corner, (h["x"], *boxes[k][1:]), "#%02x%02x%02x" % color, n / len(px), bool(h.get("near"))))
                break
            else:
                choice.append(None)
    html = html_path.read_text(encoding="utf-8")
    head, *secs = html.split("<section data-slide")
    name = lg["name"]
    pages = []
    for i, sec in enumerate(secs):
        no = i + 1
        if choice[i] is None:
            pages.append({"no": no, "off": True})
            continue
        corner, box, color, share, near = choice[i]
        x, _, w, _ = box
        if corner == "bottom-left":                                           # 下の文字はロゴの右
            left = x + w + LOGO_GAP
            end = FOOTER_END_WITH_NO if 'class="pageno"' in sec else FOOTER_END
            if info.get("footer") and T.text_width(info["footer"], info.get("footer_px", 22)) > end - left - 8:
                info["warnings"].append(f"{no}枚目: ロゴを左下に置くと下の文字が1行に入らない（幅 {end - left}px）。短くするか、ロゴを右下に置く")
            fpx = f" font-size: {info['footer_px']}px;" if info.get("footer_px", 22) != 22 else ""
            sec = re.sub(r'(data-name="下の文字")(?: style="[^"]*")?>', rf'\1 style="left: {left}px; width: {end - left}px;{fpx}">', sec, count=1)
        look = logo_look(lg["lum"], lg.get("white_lum"), color)                # 地の上で読めるか（読めなければ白いロゴ・それも無ければステッカー）
        use = lg["white_name"] if look["variant"] == "white" else name
        bx, by, bw, bh = box
        outside = bx - LOGO_STICKER_PAD < 0 or by - LOGO_STICKER_PAD < 0 or bx + bw + LOGO_STICKER_PAD > 1920 or by + bh + LOGO_STICKER_PAD > 1080
        # 余白の帯に絵・文字・透かしがかかるか、帯がページの外へ出るページでは、余白をとらずにロゴと同じ大きさの地にする（覆わない・はみ出さない）
        pad = 0 if near or outside else LOGO_STICKER_PAD
        sec = sec.replace('      <aside class="notes">', "".join(f"      {ln}\n" for ln in logo_parts(box, corner, use, look["plate"], look["sticker"], pad))
                          + '      <aside class="notes">', 1)
        pages.append({"no": no, "corner": corner, "x": x, "plate": look["plate"], "variant": look["variant"], "sticker": look["sticker"]})
        if share < LOGO_GROUND_SHARE:
            info["warnings"].append(f"{no}枚目: ロゴの周りの地がまだら（一番多い色 {color} が {share:.0%}）。地はその色で塗った")
        secs[i] = sec
    html_path.write_text("<section data-slide".join([head, *secs]), encoding="utf-8")
    lg["pages"] = pages


def error_section(no: int, spec, why: str) -> str:
    """review で、組めなかったページの代わりに置く枠（理由を出す）。deck の出力には入らない。"""
    kind = spec.get("type") if isinstance(spec, dict) else None
    return (f'    <section data-slide data-type="error" data-transition="none">\n'
            f'      <div class="center" style="left: 120px; top: 120px; width: 1680px; height: 840px; gap: 24px;">\n'
            f'        <div style="font-size: 48px; line-height: 1.4; font-weight: 700;">{no}枚目を描けない{T.esc_plain("（" + str(kind) + "）") if kind else ""}</div>\n'
            f'        <div style="font-size: 28px; line-height: 1.6; white-space: pre-wrap;">{T.esc_plain(why)}</div>\n'
            f'      </div>\n'
            f'      <aside class="notes"></aside>\n    </section>')


def build_html(script_path, out_dir, theme=None, mode=None, placeholder=False, style=None, logo=None, logo_position=None,
               watermark=None, image_look=None, page_errors=None, logo_white=None):
    """台本 → <out_dir>/deck.html と assets/。(html のパス, build 情報の dict) を返す。誤りは DeckError。

    build 情報: {"title", "mode", "theme", "html", "warnings": [文…], "images": [枠…],
                 "slides": [{"no", "type", "clicks", "transition"}]}
    warnings は placeholder で仮の枠を描いたこと。rc を変えない
    images は画像の枠の一覧（image_slots と同じ形）
    placeholder=True なら、無い画像を灰色の仮の枠にする（下書き用。仮の枠の文字は検品の H-3 に掛かる）。
    "generated" なら prompt だけの枠（Codex で描く枠）だけを仮にする（描く前の検査用）
    image_look は生成の枠の画風（photo・illustration・handdrawn）。省けばスタイルの image_look（ADR 0011）
    logo はロゴの画像のパス。logo_position（bottom-right 既定・bottom-left・top-right）の角から順に、空いている所に置く
    （fit_logo_plates）
    page_errors（review 用）に dict を渡すと、ページごとの誤り（DeckError）で止まらず、{何枚目: 理由} をそこへ集めて、そのページには
    理由を出す枠（error_section）を置いて残りを組む。そのページが途中まで足した素材・枠・警告・色の使用は捨てる。
    写真の上の文字の読みやすさ（資料全体の検査）の誤りは 0 番に入れる。テーマ・字体・台本全体の誤りは、これまでどおり DeckError
    watermark は透かしの文字。全ページ（表紙・写真も）の中央下の端に置く。PPTX では一番上の、選べない部品になる（ADR 0009）
    """
    script_path = pathlib.Path(script_path).expanduser().resolve()
    out_dir = pathlib.Path(out_dir).expanduser().resolve()
    sc = load_script(script_path)
    mode = mode or sc.get("mode", "talk")
    if mode not in MODES:
        raise DeckError(f"mode は talk か handout（{mode!r}）")
    cfg = load_config()
    gen_dir = K.area_path(K.root("html-slide", cfg), script_path.parent)   # 生成の絵の置き場（ADR 0014）
    tpath = resolve_theme(theme or sc.get("theme"), script_path.parent, cfg)
    sty = DS.load(style)              # スタイル（standard・visual・カスタム。ADR 0005）。台本に書いた値が勝つ
    import imagegen as G
    image_look = G.look_of(image_look or sty.get("image_look"))
    th = DS.look_theme(load_theme(tpath), sty["look"])
    pal = palette(th)
    bad = contrast_problems(pal)
    if bad:
        raise DeckError(f"テーマ {th['name']} の色で読めない文字がある:\n  " + "\n  ".join(bad))
    family, files, font_warning = resolve_font(th, cfg)
    T.use_fonts(files["regular"], files["bold"])

    footer = sc.get("footer") or ""
    if not isinstance(footer, str):
        raise DeckError("footer は文字で書く")
    numbers = sc.get("page_numbers", False)          # 既定はオフ。出すときは中央下（2026-10-06・ADR 0008）
    footer_px = 22                                   # 注記の大きさ。1行に入らなければ 20（DADS の段）まで下りる
    footer_room = (FOOTER_END_WITH_NO if numbers else FOOTER_END) - FOOTER_LEFT - 8
    if footer and T.text_width(footer, 22) > footer_room and T.text_width(footer, 20) <= footer_room:
        footer_px = 20
    footer_long = bool(footer) and T.text_width(footer, footer_px) > footer_room
    logo_position = logo_position or "bottom-right"
    if logo_position not in LOGO_POSITIONS:
        raise DeckError(f"ロゴの位置（--logo-position）は {' / '.join(LOGO_POSITIONS)} のどれか（{logo_position!r}）")
    watermark = (watermark or "").strip()
    if "\n" in watermark:
        raise DeckError("透かし（--watermark）は1行で書く")
    if footer_long:
        # 22px は注記の下限で縮めない。2行に折れると、透かしの帯（1048px〜）にかかる
        why = f"footer が1行に入らない（20px・幅 {footer_room + 8}px{'。ページ番号を出すと狭い' if numbers else ''}）"
        if watermark:
            raise DeckError(f"{why}。透かしの帯にかかるので、短くする: {footer}")
        footer_warning = f"{why}ので2行に折れる。短くする"
    else:
        footer_warning = None
    logo_path, logo_geo = load_logo(logo, logo_white)
    assets: list = []
    logo_name = None
    if logo_path:
        logo_name = "logo" + logo_path.suffix.lower()
        assets.append((logo_path, logo_name) if not logo_geo["trim"] else (None, logo_name))
    slots: list = []
    img_warns: list = list(sty.get("retired") or [])      # 退役した変化形を使うスタイルの注意（rc は変えない）
    used_overlays: dict = {}
    sections, info_slides = [], []
    chapter = 0
    for no, spec in enumerate(sc["slides"], 1):
        state = (len(assets), len(slots), len(img_warns), dict(used_overlays))
        try:
            if not isinstance(spec, dict):
                raise DeckError(f"{no}枚目: スライドはオブジェクトで書く")
            spec, styled = DS.apply(sty, dict(spec), no, mode)
            if spec.get("type") == "section":
                chapter += 1
                spec["_auto_number"] = chapter
            if spec.get("type") in ("cover", "section"):
                spec["_motif_seed"] = sc.get("title") or script_path.stem   # layout: graphic の図柄の既定（資料の中でそろえる）
            steps_on = spec.get("steps", True)
            if not isinstance(steps_on, bool):
                raise DeckError(f"{no}枚目（{spec.get('type')}）: steps は true か false")
            s = T.Slide(no, spec, pal, flat=not steps_on, script_dir=script_path.parent, assets=assets,
                        placeholder=placeholder, slots=slots, warnings=img_warns, overlays=used_overlays,
                        still=(mode == "handout"), image_look=image_look,   # 配る資料は動きなし（読む・直す・PDF にする用）
                        gen_dir=gen_dir, look=sty["look"])
            parts, chrome = T.build_slide(s)
            parts += T.overlay_parts(s)   # ページに重ねる絵（どの型にも。型の中身の上・下の文字やページ番号の下）
            if s.chars and not s.chars_used:
                img_warns.append(f"{no}枚目（{spec['type']}）: _characters を描き込まなかった（絵で描く図解の枠には、キャラを描かない）"
                                 if s.chars_skipped else
                                 f"{no}枚目（{spec['type']}）: _characters を描き込む枠が無い（prompt だけの画像の枠に描く。"
                                 "持ち込みの絵と枠の無いページには描かない）")
            if spec["type"] in sty.get("expects_images", ()) and not spec.get("image"):
                img_warns.append(f"{no}枚目（{spec['type']}）: スタイル {sty['name']} では画像を置く型だが、image が無い"
                                 "（prompt を書けば Codex で描いて埋める）")
            clicks = s.clicks if steps_on else 0
            imported = getattr(s, "imported", False)
            # 取り込んだページは talk の代わりに notes（元の PPTX のノート）を持てる。［クリック］の数は照合しない（ADR 0025）
            talk = [spec["notes"] or ""] if imported and "notes" in spec and "talk" not in spec else talk_lines(no, spec, clicks)
            tr = spec.get("transition") or "fade"
            if tr in RETIRED_TRANSITIONS:
                img_warns.append(f"{no}枚目（{spec.get('type')}）: transition: {tr} は退役した（ブラウザで再現できない・{RETIRED_TRANSITIONS[tr]} に替えて描く）。台本から外す")
                tr = RETIRED_TRANSITIONS[tr]
            if tr not in TRANSITIONS:
                raise DeckError(f"{no}枚目（{spec.get('type')}）: transition は {' / '.join(TRANSITIONS)} のどれか")
            if mode == "handout":
                tr = "none"                                         # 切り替えの効果も付けない（1枚ずつめくって読む）
            if chrome and not getattr(s, "no_band", False):          # 上に写真の帯を置く型は、上の帯を出さない
                parts.insert(0, '<div class="band" data-keep="band" data-name="上の帯"></div>')
            if chrome:
                if footer:
                    fs = (f' style="{"font-size: 20px; " if footer_px == 20 else ""}'
                          f'{"width: %dpx;" % (FOOTER_END_WITH_NO - FOOTER_LEFT) if numbers else ""}"') if (numbers or footer_px == 20) else ""   # 中央下の番号の手前まで
                    parts.append(f'<div class="footer" data-keep="footer" data-name="下の文字"{fs}>{T.esc(footer)}</div>')
                if numbers:
                    parts.append(f'<div class="pageno" data-keep="pageno" data-name="ページ番号">{no}</div>')
            if watermark:                                            # 全ページ・一番上（ロゴは後から足すが、重ならない）
                parts.append(f'<div class="watermark" data-keep="watermark" data-name="透かし">{T.esc(watermark)}</div>')
            notes = (CLICK.join(talk) if mode == "talk" else "\n".join(x for x in talk if x))
            body = "\n      ".join(parts)
            extra = ""
            if imported:
                extra = " data-imported" + (f' style="{T.esc_plain(s.section_style)}"' if getattr(s, "section_style", None) else "")
            sections.append(f'    <section data-slide data-type="{spec["type"]}" data-transition="{tr}"{extra}>\n      {body}\n'
                            f'      <aside class="notes">{T.esc_plain(notes)}</aside>\n    </section>')
            info_slides.append({"no": no, "type": spec["type"], "styled": styled,
                                "clicks": clicks if mode == "talk" else 0, "transition": tr})
        except DeckError as e:
            if not str(e).startswith(f"{no}枚目"):      # 何枚目かを言わない誤り（表のマスが入らない、など）にも、ページを添える
                kind = spec.get("type") if isinstance(spec, dict) else None
                e = DeckError(f"{no}枚目{'（' + str(kind) + '）' if kind else ''}: {e}")
            if page_errors is None:
                raise e
            # 止まらずに描く（review）。この回が途中まで足した素材・画像の枠・警告・色の使用を捨てる。章の番号は台本の順で数えたまま
            del assets[state[0]:], slots[state[1]:], img_warns[state[2]:]
            used_overlays.clear()
            used_overlays.update(state[3])
            page_errors[no] = str(e)
            sections.append(error_section(no, spec, str(e)))
            info_slides.append({"no": no, "type": "error", "styled": {}, "clicks": 0, "transition": "none"})

    bad = overlay_problems(pal, used_overlays)
    if bad:
        why = f"テーマ {th['name']} の色で、写真の上の文字が読めない:\n  " + "\n  ".join(bad)
        if page_errors is None:
            raise DeckError(why)
        page_errors[0] = why
    if any(x["origin"] == "generated" and x["exists"] for x in slots):
        K.area("html-slide", cfg, script_path.parent)              # 使った時刻を書く（上限で消す順は、古く使った区画から）
    out_dir.mkdir(parents=True, exist_ok=True)
    if logo_path and logo_geo["white"]:                             # 白いロゴ（暗い地のページで使う）。余白を切って PNG で置く
        (out_dir / "assets").mkdir(exist_ok=True)
        from PIL import Image
        with Image.open(logo_geo["white"]["path"]) as im:
            (im.crop(tuple(logo_geo["white"]["trim"])) if logo_geo["white"]["trim"] else im).convert("RGBA").save(out_dir / "assets" / "logo-white.png")
    if assets:
        (out_dir / "assets").mkdir(exist_ok=True)
        for src, name in assets:
            dest = out_dir / "assets" / name
            dest.unlink(missing_ok=True)                            # 前の回の張り（ハードリンク）に書き込まない
            if src is None:                                         # 透明な余白を切ったロゴ（load_logo）
                from PIL import Image
                with Image.open(logo_path) as im:
                    im.crop(tuple(logo_geo["trim"])).save(dest)
                continue
            if gen_dir in pathlib.Path(src).parents:                # 描いた絵は区画から張る（同じ絵で場所を二重に取らない）
                try:
                    os.link(src, dest)
                    continue
                except OSError:
                    pass                                            # 別のボリュームなど。写す
            shutil.copyfile(src, dest)
    theme_css = " ".join(f"--{k}: {v};" for k, v in pal.items() if not k.startswith("_"))
    title = str(sc.get("title") or script_path.stem)
    html = (TEMPLATE.read_text(encoding="utf-8")
            .replace("{{TITLE}}", T.esc_plain(title))
            .replace("{{FONT_FACES}}", font_faces(family, files))
            .replace("{{THEME}}", theme_css)
            .replace("{{FONT_FAMILY}}", f'"{family}", sans-serif')
            .replace("{{LOOK}}", DS.look_css(sty["look"]))
            .replace("{{SLIDES}}", "\n".join(sections)))
    html_path = out_dir / "deck.html"
    html_path.write_text(html, encoding="utf-8")
    info = {"title": title, "mode": mode, "theme": str(tpath), "html": str(html_path),
            "style": sty["name"], "style_description": sty["description"], "image_look": image_look,
            "warnings": img_warns + ([logo_geo["warning"]] if logo_geo and logo_geo["warning"] else []) + ([footer_warning] if footer_warning else []),
            "font": family, "font_note": font_warning,       # 字体が既定の Noto Sans JP でないときの理由（警告ではない。入口が注として出す）
            "images": slots, "cache": str(gen_dir),
            "logo": ({"path": str(logo_path), "name": logo_name, "position": logo_position, "lum": logo_geo["lum"],
                      "white_name": "logo-white.png" if logo_geo["white"] else None,
                      "white_lum": logo_geo["white"]["lum"] if logo_geo["white"] else None,
                      **{k: logo_geo[k] for k in ("x", "y", "w", "h", "scale")}} if logo_path else None),
            "slides": info_slides}
    if watermark:
        info["watermark"] = watermark
    if footer:
        info["footer"] = footer
        info["footer_px"] = footer_px
    if logo_path:
        fit_logo_plates(html_path, info)          # ページごとにロゴの角と地の色を決めて書き入れる・写真のページは置かない
    return html_path, info


def image_slots(script_path, theme=None, style=None, image_look=None) -> list[dict]:
    """台本の全画像の枠。画像が無くても止めない（仮の枠で組んで数える）。

    1つの枠: {"slide", "type", "slot"（枠の名前）, "width", "height"（枠の CSS px）, "aspect", "size"（画像生成の
    大きさ 1024x1024 / 1536x1024 / 1024x1536 のうち縦横比が一番近いもの）, "crop"（切り抜き方）, "prompt",
    "prompt_full"（「文字・ロゴ・透かしを描かない」「文字を重ねる側を空ける」を足したもの）, "focus", "alt",
    "clear"（文字を重ねる側。無ければ None）, "origin"（path・placed・generated）, "path"（在るファイルか置き場）,
    "default_path", "exists"}。生成の枠には "key"・"gen_path"・"gen_text"（Codex に渡す描く指示）・"shape"・"image_look"・
    "characters" も入る
    """
    import tempfile
    with tempfile.TemporaryDirectory(prefix="html-slide-slots-") as tmp:
        _, info = build_html(script_path, tmp, theme=theme, placeholder=True, style=style, image_look=image_look)
    return info["images"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="資料の台本（JSON）→ HTML")
    ap.add_argument("--script", required=True)
    ap.add_argument("--out", required=True, help="HTML の出力先")
    ap.add_argument("--theme")
    ap.add_argument("--mode", choices=MODES)
    ap.add_argument("--json", action="store_true", help="build 情報を JSON で出す")
    ap.add_argument("--placeholder", action="store_true", help="無い画像を灰色の仮の枠にする（下書き用）")
    ap.add_argument("--slots", action="store_true", help="画像の枠の一覧を JSON で出して終わる")
    a = ap.parse_args(argv)
    try:
        if a.slots:
            print(json.dumps(image_slots(a.script, a.theme), ensure_ascii=False, indent=2))
            return 0
        path, info = build_html(a.script, a.out, a.theme, a.mode, placeholder=a.placeholder)
    except DeckError as e:
        print(f"deck: {e}", file=sys.stderr)
        return 2
    for w in info["warnings"]:
        print(f"警告: {w}", file=sys.stderr)
    if a.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
    else:
        clicks = sum(x["clicks"] for x in info["slides"])
        print(f"{path}（{len(info['slides'])} 枚・クリック {clicks} 回・{info['mode']}）")
    return 0


if __name__ == "__main__":
    for _out in (sys.stdout, sys.stderr):   # Windows の既定（cp932・\r\n）でなく UTF-8・\n で出す。読むのはエージェントとサーバ
        _out.reconfigure(encoding="utf-8", newline="\n")
    sys.exit(main())
