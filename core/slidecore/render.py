"""資料 → engine.mjs（Chrome）→ 測った結果と出力。job と result の形はここが正本。

job:    {title, root, taste: {css, dir, never_flood}, faces: [{family, weight, file, data}], limits, chrome: {footer, page_numbers, watermark, logo},
         pages: [{id, title, html, broken, dir}], gen: {"ページ/枠": 絵のパス}, want: {slots_only}, out: {html, shots, pdf}}
result: {pages: [{id, findings, literals, cells, heads, chars, role, title_ok}], doc: [findings], slots, fonts, outputs, chrome}
"""
from __future__ import annotations

import base64
import io
import json
import statistics
import subprocess
import tempfile
from pathlib import Path

from . import browser as B
from . import deckio as D
from . import modes as M
from . import fonts as F
from . import palette as P
from . import places as PL
from . import tastes as T

ENGINE = Path(__file__).resolve().parents[1] / "web" / "engine.mjs"
SKILL = "slide"
TIMEOUT = 900
LOGO_W, LOGO_H = 320, 44        # ロゴの枠（縦横比を保って収める。引き伸ばさない）


class RenderError(Exception):
    def __init__(self, msg: str, rc: int = 1):
        super().__init__(msg)
        self.rc = rc


def _logo(path, root: Path, what: str) -> tuple:
    from PIL import Image
    p = Path(str(path)).expanduser()
    p = p if p.is_absolute() else root / p
    if not p.is_file():
        raise D.DeckError(f"{what}の画像が無い: {path}")
    if p.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
        raise D.DeckError(f"{what}は PNG・JPEG・WebP のどれか: {p.name}")
    try:
        with Image.open(p) as im:
            im = im.convert("RGBA")
    except OSError as e:
        raise D.DeckError(f"{what}を読めない: {p.name}（{e}）")
    box = im.getchannel("A").getbbox()
    if box is None:
        raise D.DeckError(f"{what}が全部透明: {p.name}")
    im = im.crop(box)
    alpha = im.getchannel("A").histogram()
    lum = None
    if sum(alpha[:201]) / max(1, sum(alpha)) >= 0.02:       # 透ける所の無い画像は自分の地を持つ。明るさは測らない
        small = im.copy()
        small.thumbnail((200, 200))
        px = list(zip(*[iter(small.tobytes())] * 4))
        px = [q for q in px if q[3] > 200] or [q for q in px if q[3] > 0]
        lum = statistics.median(P.lum("#%02x%02x%02x" % q[:3]) for q in px)
    k = min(1.0, LOGO_W / im.width, LOGO_H / im.height)
    size = (max(1, round(im.width * k)), max(1, round(im.height * k)))
    if im.width > size[0] * 3:                               # 3 倍より大きい原本は、にじまない範囲で縮めて埋め込む
        im = im.resize((size[0] * 3, max(1, round(size[0] * 3 * im.height / im.width))), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(), size, lum


def job_of(deck: D.Deck, taste: T.Taste, *, out: dict | None = None, gen: dict | None = None, slots_only: bool = False) -> tuple[dict, list[str]]:
    raw = deck.raw
    logo = None
    if not raw.get("logo") and taste.brand.logo:            # 資料に書いたロゴが、ブランドのロゴに勝つ
        raw = {**raw, "logo": taste.brand.logo, "logo_white": raw.get("logo_white") or taste.brand.logo_white}
    elif raw.get("logo") and not raw.get("logo_white") and taste.brand.logo and Path(taste.brand.logo) == (deck.root / raw["logo"]).resolve():
        raw = {**raw, "logo_white": taste.brand.logo_white}
    if raw.get("logo"):
        data, (w, h), lum = _logo(raw["logo"], deck.root, "ロゴ")
        logo = {"data": data, "w": w, "h": h, "lum": lum, "white": None, "white_lum": None,
                "order": D.LOGO_POSITIONS[raw.get("logo_position") or "bottom-right"]}
        if raw.get("logo_white"):
            logo["white"], _, wl = _logo(raw["logo_white"], deck.root, "白いロゴ")
            logo["white_lum"] = 1.0 if wl is None else wl
    elif raw.get("logo_white"):
        raise D.DeckError("logo_white は logo と一緒に書く")
    cfg = PL.load_config(SKILL)
    chrome = {"footer": (raw.get("footer") or "").strip(), "page_numbers": raw.get("page_numbers", True),
              "watermark": (raw.get("watermark") or "").strip(), "logo": logo}
    texts = [p.html for p in deck.pages] + [chrome["footer"], chrome["watermark"], taste.css]
    faces, notes = F.faces(taste.fonts, taste.dir, texts, cfg)
    return {"title": deck.title, "root": str(deck.root), "taste": {"css": taste.css, "dir": str(taste.dir), "never_flood": None if taste.brand.primary_ground else taste.brand.primary}, "faces": faces, "limits": taste.limits, "player": M.player(deck),
            "chrome": chrome, "pages": [{"id": p.id, "title": p.title, "mode": p.mode, "html": p.html, "broken": p.broken, "dir": str(p.file.parent if p.file else deck.root)} for p in deck.pages],
            "gen": gen or {}, "want": {"slots_only": slots_only}, "out": out or {}}, notes


def lacking() -> str:
    """Chrome で描く道具が足りなければ、その文（足りていれば空）。"""
    lack = B.missing(B.core_cfg())
    return "・".join(lack) + "。" + B.SETUP_HINT if lack else ""


def run(job: dict) -> dict:
    lack = lacking()
    if lack:
        raise RenderError(lack, 4)
    node, _ = B.node(B.core_cfg())
    with tempfile.TemporaryDirectory(prefix="slide-core-") as tmp:
        j, r = Path(tmp) / "job.json", Path(tmp) / "result.json"
        j.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
        try:
            got = subprocess.run([node, str(ENGINE), str(j), str(r)], capture_output=True, text=True, encoding="utf-8", timeout=TIMEOUT, env=B.child_env(B.core_cfg()))
        except subprocess.TimeoutExpired:
            raise RenderError(f"Chrome の処理が {TIMEOUT} 秒で終わらない")
        if got.returncode != 0 or not r.is_file():
            raise RenderError("Chrome の処理に失敗した: " + (got.stderr.strip() or got.stdout.strip())[-800:])
        return json.loads(r.read_text(encoding="utf-8"))
