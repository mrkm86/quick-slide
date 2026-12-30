"""資料 → engine.mjs（Chrome）→ 測った結果と出力。job と result の形はここが正本。

job:    {title, root, taste: {css, dir, never_flood}, faces: [{family, weight, file, data}], limits, chrome: {footer, page_numbers, watermark, logo},
         pages: [{id, title, html, broken, dir, logo?（1 枚絵のページのロゴの置き場）}], gen: {"ページ/枠": 絵のパス}, want: {slots_only}, out: {html, shots, pdf},
        only: [描いて測るページの番目（0 から）] か null（全部）}
result: {pages: [{id, findings, literals, chars, steps, said}], doc: [findings], slots, fonts, outputs, chrome}
"""
from __future__ import annotations

import base64
import io
import json
import queue
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import browser as B
from . import deckio as D
from . import modes as M
from . import oscompat as OS
from . import fonts as F
from . import palette as P
from . import places as PL
from . import progress as PR
from . import tastes as T
from .oserrors import describe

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
        raise D.DeckError(describe(e, f"{what}を読めない", p, unknown="画像として読めない"))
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


def job_of(deck: D.Deck, taste: T.Taste, *, out: dict | None = None, gen: dict | None = None, slots_only: bool = False, only: list[int] | None = None) -> tuple[dict, list[str]]:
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
    if chrome["footer"] and any(p.mode == "image" for p in deck.pages):
        file = M.image().foot_font()
        if file:   # data を持たせない: 配る deck.html には字体を埋め込まない
            faces.append({"family": "qs-foot-pic", "weight": 700, "file": file, "data": None})
    pages = [{"id": p.id, "title": p.title, "mode": p.mode, "html": p.html, "broken": p.broken, "dir": str(p.file.parent if p.file else deck.root)} for p in deck.pages]
    for page, p in zip(pages, deck.pages) if logo else ():     # 1 枚絵のページは全面が絵なので、置き場は画素を見て決める
        picture = (gen or {}).get(f"{p.id}/page")
        if p.mode == "image" and not p.broken and picture and Path(picture).is_file():
            mine, white = (deck.root / Path(str(raw[k])).expanduser() if raw.get(k) else None for k in ("logo", "logo_white"))
            page["logo"] = M.image().logo_spot(deck, p, taste, picture, mine, white, raw.get("logo_position") or "bottom-right")
    return {"title": deck.title, "root": str(deck.root), "taste": {"css": taste.css, "dir": str(taste.dir), "motion": taste.motion, "never_flood": None if taste.brand.primary_ground else taste.brand.primary}, "faces": faces, "limits": taste.limits, "player": M.player(deck),
            "chrome": chrome, "pages": pages,
            "gen": gen or {}, "want": {"slots_only": slots_only}, "out": out or {}, "only": only}, notes


def lacking() -> str:
    """Chrome で描く道具が足りなければ、その文（足りていれば空）。"""
    lack = B.missing(B.core_cfg())
    return "・".join(lack) + "。" + B.SETUP_HINT if lack else ""


def _node(cmd: list[str], env: dict) -> tuple[int, str, str]:
    """engine.mjs を起こし、終わるまで進みの行（`@ページ 何番目 全部 番号` など）を文にして出す。(rc, 進み以外の stdout, stderr)。"""
    # 時間切れ・中断では、node の組に SIGTERM を送って待つ（node が Chrome を閉じる。いきなり SIGKILL すると残る・docs/adr/0068）
    try:
        p = OS.popen_group(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", env=env)
    except OSError as e:
        e.launch = True                          # 起こせなかった失敗。文は入口の describe が作る
        raise
    late, errs, said = threading.Event(), [], []
    stopping, stopped, gave_up = threading.Lock(), threading.Event(), threading.Event()
    state, why = OS.STOPPED, ""      # 最後の停止の結果

    def stop():
        # node が先に終わっても、組に孫が残りうるので、終了コードは見ない。空の組には合図を送らない
        nonlocal state, why
        with stopping:                      # タイマーと後片付けが重なっても、止め終わるのは 1 回
            if not stopped.is_set():
                state, why = OS.stop_own(p)
                if state != OS.FAILED:
                    stopped.set()           # 失敗したら、後片付けがもう一度止める

    def end():
        late.set()
        try:
            stop()
        finally:
            # 停止の結果に関係なく、残りを読む少しの間のあと打ち切る（孫が出力の口を握ると、読み取りが終わらない）
            reader.join(1)
            gave_up.set()

    lines: queue.Queue = queue.Queue()

    def read():
        try:
            for line in p.stdout:
                lines.put(line)
        finally:
            lines.put(None)

    clock = threading.Timer(TIMEOUT, end)
    reader = threading.Thread(target=read, daemon=True)
    drain = threading.Thread(target=lambda: errs.extend(p.stderr), daemon=True)
    done = False
    try:
        clock.start(), reader.start(), drain.start()
        while not gave_up.is_set():
            try:
                line = lines.get(timeout=0.2)
            except queue.Empty:
                continue
            if line is None:
                break
            w = line.split()
            if w[:1] == ["@page"]:
                PR.say(PR.pages(int(w[1]), int(w[2]), int(w[3]), "確かめている"))
            elif w[:1] == ["@pdf"]:
                PR.say("PDF を書き出している")
            else:
                said.append(line)
        while not gave_up.is_set() and p.poll() is None:
            time.sleep(0.05)
        if not gave_up.is_set():
            drain.join(5)
        done = True
    finally:
        with OS.hold_signals():             # 停止の途中の Ctrl+C・SIGTERM は、止め終わってから受ける
            try:
                clock.cancel()
                if clock.ident is not None:
                    clock.join()            # 動きだした停止を待ってから、下の後始末をする
            finally:
                stop()
                # 正常に終わった子の「確認できない」は成功。時間切れ・例外・中断では知らせる
                if state == OS.FAILED or (state == OS.UNVERIFIED and (late.is_set() or not done)):
                    print(f"NG: {why}", file=sys.stderr, flush=True)
    if late.is_set():
        raise RenderError(f"Chrome の処理が {TIMEOUT} 秒で終わらない")
    if state == OS.FAILED:
        raise RenderError(why)
    return p.returncode, "".join(said), "".join(errs)


def run(job: dict) -> dict:
    lack = lacking()
    if lack:
        raise RenderError(lack, 4)
    node, _ = B.node(B.core_cfg())
    with tempfile.TemporaryDirectory(prefix="slide-core-") as tmp:
        j, r = Path(tmp) / "job.json", Path(tmp) / "result.json"
        j.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
        rc, said, why = _node([node, str(ENGINE), str(j), str(r)], B.child_env(B.core_cfg()))
        if rc != 0 or not r.is_file():
            raise RenderError("Chrome の処理に失敗した: " + (why.strip() or said.strip())[-800:])
        return json.loads(r.read_text(encoding="utf-8"))
