"""ページの描き方（deck.json の `mode`）。描き方の中身はそれぞれのスキルが持ち、芯は名前で隣のスキルを読む（ADR 0040）。

    html    pages/*.html をそのまま
    image   1 枚まるごと絵（skills/image-slide/scripts/image_page.py が、全面の絵の枠のページにする）
    motion  pages/*.html に時間の属性（web/motion.js が読む。止めれば html と同じページ）
"""
from __future__ import annotations

import base64
import importlib.util
import sys
from pathlib import Path

MODES = ("html", "image", "motion")
DEFAULT = "html"
NAMES = {"html": "図解", "image": "1 枚の絵", "motion": "動き"}
SKILLS = Path(__file__).resolve().parents[2] / "skills"


PLAYER = {"notes": bool, "sound": bool, "guide": bool, "autoplay": bool, "dur": int, "bgm": str, "bgm_volume": float}
MUSIC = {".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".ogg": "audio/ogg", ".wav": "audio/wav"}


def player_errors(raw) -> str:
    """deck.json の `player`（発表の部品の設定）の誤り。無ければ空。"""
    if not isinstance(raw, dict):
        return "player は {notes, sound, guide, autoplay, dur, bgm, bgm_volume} で書く"
    odd = sorted(set(raw) - set(PLAYER))
    if odd:
        return f"player に知らないキー: {', '.join(odd)}（使えるのは {'・'.join(PLAYER)}）"
    for k, v in raw.items():
        want = PLAYER[k]
        if want is bool and not isinstance(v, bool):
            return f"player の {k} は true か false で書く"
        if want is int and (isinstance(v, bool) or not isinstance(v, int) or v < 200):
            return f"player の {k} はミリ秒（200 以上の整数）で書く"
        if want is float and (isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 1):
            return f"player の {k} は 0 から 1 の数で書く"
        if want is str and (not isinstance(v, str) or Path(v).suffix.lower() not in MUSIC):
            return f"player の {k} は音のファイル（{'・'.join(MUSIC)}）のパスで書く"
    return ""


def player(deck) -> dict | None:
    """発表の部品（motion-slide の player/）。motion のページがあるか、deck.json に player を書いた資料だけに入れる。"""
    raw = deck.raw.get("player")
    if not moves(deck):
        return None
    raw = raw or {}
    here = SKILLS / "motion-slide" / "player"
    config = {k: v for k, v in raw.items() if k not in ("notes", "bgm")}
    if any(p.talks for p in deck.pages):
        config["talk"] = [[len(t) for t in p.talks] for p in deck.pages]      # 字数だけ。自動再生の長さに使う
    if raw.get("notes"):                                     # 話す台本は、書いたときだけ配る 1 枚に入れる
        config["notes"] = [p.talks for p in deck.pages]
    if raw.get("bgm"):
        f = (deck.root / raw["bgm"]).resolve()
        config["bgm"] = f"data:{MUSIC[f.suffix.lower()]};base64,{base64.b64encode(f.read_bytes()).decode()}"
    return {"js": (here / "player.js").read_text(encoding="utf-8"), "css": (here / "player.css").read_text(encoding="utf-8"), "config": config}


def moves(deck) -> bool:
    """発表の部品が入る資料か（motion のページがあるか、deck.json に player を書いた資料）。自動再生と動画が使えるのはこれだけ。"""
    return deck.raw.get("player") is not None or any(p.mode == "motion" for p in deck.pages)


def _part(name: str, *path: str):
    """描き方のスキルの部品を、使うときだけ読む。"""
    name = f"slidecore_{name}"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, SKILLS.joinpath(*path))
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        try:
            spec.loader.exec_module(mod)
        except BaseException:
            del sys.modules[name]
            raise
    return sys.modules[name]


def image():
    """1 枚絵のページの部品（image_page）。"""
    return _part("image_page", "image-slide", "scripts", "image_page.py")


def video():
    """自動再生を動画にする部品。"""
    return _part("video", "motion-slide", "scripts", "video.py")
