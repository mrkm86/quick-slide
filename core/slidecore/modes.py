"""ページの描き方（deck.json の `mode`）。描き方の中身はそれぞれのスキルが持ち、芯は名前で隣のスキルを読む（ADR 0040）。

    html    pages/*.html をそのまま
    image   1 枚まるごと絵（skills/image-slide/scripts/image_page.py が、全面の絵の枠のページにする）
    motion  pages/*.html に時間の属性（web/motion.js が読む。止めれば html と同じページ）
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

MODES = ("html", "image", "motion")
DEFAULT = "html"
SKILLS = Path(__file__).resolve().parents[2] / "skills"


def image():
    """1 枚絵のページの部品（image_page）。使うときだけ読む。"""
    name = "slidecore_image_page"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, SKILLS / "image-slide" / "scripts" / "image_page.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        try:
            spec.loader.exec_module(mod)
        except BaseException:
            del sys.modules[name]
            raise
    return sys.modules[name]
