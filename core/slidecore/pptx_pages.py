"""ページの画像を 1 枚ずつ貼った PPTX（ノートに話す台本・代替テキストに題）。中の文字は直せない（直すのはページの HTML）。"""
from __future__ import annotations

from pathlib import Path

from . import oscompat as OS


def write(pages: list[dict], out: Path, title: str) -> None:
    """pages: [{png, title, talk}]"""
    from pptx import Presentation
    from pptx.util import Emu
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)
    prs.core_properties.title = title
    for i, p in enumerate(pages, 1):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        pic = s.shapes.add_picture(str(p["png"]), 0, 0, prs.slide_width, prs.slide_height)
        pic.name = f"ページ {i}"
        pic._element.nvPicPr.cNvPr.set("descr", p["title"])
        if p["talk"]:
            s.notes_slide.notes_text_frame.text = p["talk"]
    tmp = out.with_suffix(".tmp.pptx")
    prs.save(str(tmp))
    OS.replace(tmp, out)
