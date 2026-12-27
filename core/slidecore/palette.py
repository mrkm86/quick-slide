"""ブランドの色（1〜2 色）から、役割の色の一式を作る（ADR 0008）。

このファイルは色の計算だけをする（標準ライブラリだけ・ファイルを読まない・ほかの部品を呼ばない）。ほかのエンジンへそのまま写せる。
計算は作るときに 1 度だけ。画面・PDF・画像・検査が同じ値を使う。色は OKLCH（見た目の明るさ・鮮やかさ・色相）で動かす。

入り口は derive(式, 主役の色, 差し色, 主役の色を地にしてよいか)。式は役割ごとに 1 つ:

    "#efebe0"        決まった色（ブランドと無関係な、紙の色など）
    "brand"          主役の色そのまま
    "tone 0.26 0.05" 主役と同じ色相で、明るさ 0.26・鮮やかさ 0.05 まで（無彩色のブランドなら無彩色のまま）
    "veil 0.12"      その地に、字の色を 12% 混ぜた色（濃い地にも薄い地にもなじむ面・罫）
    "accent"         差し色。指定が無ければ、主役と同じ色相のくすんだ中間の色（別の色相を勝手に足さない）
    "ground"         濃い地。差し色があれば主役の色（白い字が 7:1 で読めるまで濃くする）、無ければ主役の色相の、墨に近い濃い色
    "pop"            その地の上で一番目立つ色。地が主役の色なら差し色、そうでなければ主役の色
"""
from __future__ import annotations

import math
import re

HEX = re.compile(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})")
WHITE, READ, FACE, GROUND = "#ffffff", 4.6, 3.0, 7.0      # 字（検査は 4.5。丸めの分だけ上に取る）・図の面や縁・濃い地の上の白い字
EXPR = re.compile(r"#[0-9a-fA-F]{3}|#[0-9a-fA-F]{6}|brand|accent|ground|pop|tone \d*\.?\d+ \d*\.?\d+|veil \d*\.?\d+")
ROLES = ("--bg", "--ink", "--sub", "--surface", "--key", "--accent", "--rule-color", "--hair-color")
DERIVED = ("--key-text", "--key-edge", "--on-key", "--accent-text", "--accent-edge", "--on-accent", "--key-strong", "--key-soft", "--series-1", "--series-2", "--series-3", "--series-4")
BASE = {"--bg": "#ffffff", "--ink": "tone 0.26 0.06", "--sub": "tone 0.49 0.04", "--surface": "tone 0.957 0.012", "--key": "brand", "--accent": "accent",
        "--rule-color": "tone 0.26 0.06", "--hair-color": "tone 0.85 0.018"}


def rgb(h: str) -> tuple:
    h = h.strip().lstrip("#")
    h = "".join(c * 2 for c in h) if len(h) == 3 else h
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _lin(v: float) -> float:
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def _gam(v: float) -> float:
    return 12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055


def lum(h: str) -> float:
    r, g, b = (_lin(v) for v in rgb(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a: str, b: str) -> float:
    x, y = sorted((lum(a), lum(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def to_lab(h: str) -> tuple:
    r, g, b = (_lin(v) for v in rgb(h))
    m = [0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b, 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b, 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b]
    l, m_, s = (v ** (1 / 3) for v in m)
    return (0.2104542553 * l + 0.7936177850 * m_ - 0.0040720468 * s, 1.9779984951 * l - 2.4285922050 * m_ + 0.4505937099 * s, 0.0259040371 * l + 0.7827717662 * m_ - 0.8086757660 * s)


def _from_lab(L: float, a: float, b: float) -> tuple:
    l, m, s = ((L + 0.3963377774 * a + 0.2158037573 * b) ** 3, (L - 0.1055613458 * a - 0.0638541728 * b) ** 3, (L - 0.0894841775 * a - 1.2914855480 * b) ** 3)
    return (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s, -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)


def to_lch(h: str) -> tuple:
    L, a, b = to_lab(h)
    c = math.hypot(a, b)
    return L, (0.0 if c < 0.004 else c), math.degrees(math.atan2(b, a)) % 360


def lch(L: float, C: float, H: float) -> str:
    """OKLCH → #rrggbb。画面で出せない鮮やかさは、明るさと色相を保って下げる。"""
    L = min(1.0, max(0.0, L))
    lo, hi = 0.0, max(0.0, C)
    a, b = math.cos(math.radians(H)), math.sin(math.radians(H))
    fits = lambda c: all(-1e-4 <= v <= 1.0001 for v in _from_lab(L, c * a, c * b))  # noqa: E731
    if not fits(hi):
        for _ in range(24):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if fits(mid) else (lo, mid)
        hi = lo
    return "#" + "".join(f"{round(_gam(min(1.0, max(0.0, v))) * 255):02x}" for v in _from_lab(L, hi * a, hi * b))


def mix(x: str, y: str, t: float) -> str:
    """x から y へ t だけ寄せる。"""
    p, q = to_lab(x), to_lab(y)
    L, a, b = (u + (v - u) * t for u, v in zip(p, q))
    return lch(L, math.hypot(a, b), math.degrees(math.atan2(b, a)))


def readable(color: str, grounds: list[str], need: float = READ) -> str:
    """grounds のどれの上でも字として読める色。読めるならそのまま、読めなければ色相を保って濃く（暗い地なら明るく）する。"""
    if all(ratio(color, g) >= need for g in grounds):
        return color
    L, C, H = to_lch(color)
    dark = sum(lum(g) for g in grounds) / len(grounds) < 0.18
    for i in range(1, 101):
        x = L + (1 - L) * i / 100 if dark else L * (1 - i / 100)
        c = lch(x, C, H)
        if all(ratio(c, g) >= need for g in grounds):
            return c
    return WHITE if dark else "#111111"


def derive(exprs: dict, primary: str, accent: str | None = None, primary_ground: bool = True) -> tuple[dict, list[str]]:
    """({変数: #rrggbb}, 知らせること)。exprs は役割 → 式（足りない役割は BASE）。"""
    exprs = {**BASE, **exprs}
    primary, accent = primary.lower(), accent.lower() if accent else None
    L, C, H = to_lch(primary)
    notes: list[str] = []

    def ground() -> str:
        k, g = L, primary
        while ratio(g, WHITE) < GROUND:
            k -= 0.01
            g = lch(k, C, H)
        vivid = L <= 0.68 and accent and ratio(accent, g) >= 3          # 明るい主役（黄・水色）を濃くすると濁るので、地にしない
        if vivid and primary_ground:
            return g
        if vivid:
            notes.append("主役の色で全面を覆わない決まりなので、濃い背景には墨に近い色を使った")
        if L < 0.35:
            return primary if primary_ground else lch(0.2, min(C, 0.03), H)
        return lch(0.2, min(C, 0.05 if L > 0.68 else 0.08), H)

    out: dict[str, str] = {"--brand": primary, "--brand-accent": accent or primary}       # 渡された色そのもの（どのテイストでも変わらない）

    def value(x: str) -> str:
        if HEX.fullmatch(x):
            return x.lower()
        if x == "brand":
            return primary
        if x == "ground":
            return ground()
        if x.startswith("tone "):
            tl, tc = (float(v) for v in x.split()[1:])
            return lch(tl, min(tc, C), H)
        if x.startswith("veil "):
            return mix(out["--bg"], out["--ink"], float(x.split()[1]))
        if x == "accent":
            return accent or lch(0.72 if lum(out["--bg"]) < 0.18 else 0.5, min(C, 0.05), H)
        if x == "pop":
            return accent if accent and ratio(primary, out["--bg"]) < 1.6 and ratio(accent, out["--bg"]) >= 3 else primary
        raise ValueError(f"色の式が読めない: {x}")

    for r in ROLES:                 # --bg が先（ほかの役割は、地の色を見て決める）
        out[r] = value(exprs[r])
    bg = out["--bg"]
    dark = lum(bg) < 0.18
    grounds = [bg, out["--surface"]]
    for r in ("--ink", "--sub"):
        out[r] = readable(out[r], grounds)
    out["--rule-color"] = readable(out["--rule-color"], [bg], FACE)
    how = "明るくした" if dark else "濃くした"
    if dark and ratio(out["--key"], bg) < 1.35:      # 濃い地に、同じくらい濃い主役の色（縁を付けても沈む）。薄い地の明るい色は、元の色のまま縁で見分ける
        was, out["--key"] = out["--key"], readable(out["--key"], [bg], FACE)
        notes.append(f"主役の色 {was} は、このテイストの背景 {bg} とほとんど同じ明るさなので、図形の面には{how} {out['--key']} を使う")
    for r, name in (("--key", "主役の色"), ("--accent", "差し色")):
        c, t = out[r], readable(out[r], grounds)
        out[f"{r}-text"] = t
        given = c in (primary, accent)
        if t != c and given:
            notes.append(f"{'主役の色' if c == primary else '差し色'} {c} は、この背景では字が読みにくいので（{ratio(c, bg):.1f}:1）、字には同じ色相のまま{how} {t}（{r}-text）を使う。面は元の色のまま")
        weak = ratio(c, bg) < FACE
        out[f"{r}-edge"] = readable(c, [bg], FACE) if weak else c
        out[f"--on-{r[2:]}"] = next((x for x in (WHITE, bg if dark else out["--ink"], "#111111") if ratio(x, c) >= READ), max((WHITE, "#111111"), key=lambda x: ratio(x, c)))
        if weak and given:
            notes.append(f"{'主役の色' if c == primary else '差し色'} {c} の面は背景と見分けにくいので（{ratio(c, bg):.1f}:1）、線と面の縁には {r}-edge（{out[f'{r}-edge']}）を使う")
    out["--key-strong"] = mix(out["--key"], out["--ink"], 0.4)
    out["--key-soft"] = mix(out["--key"], bg, 0.72)
    # 図の系列: 主役 → 無彩色 → 差し色（無ければ主役の濃い側）→ 薄い無彩色
    out["--series-1"], out["--series-2"] = out["--key"], mix(out["--sub"], bg, 0.35)
    out["--series-3"], out["--series-4"] = out["--accent"] if accent else out["--key-strong"], mix(out["--sub"], bg, 0.65)
    return out, notes
