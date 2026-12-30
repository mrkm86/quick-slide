"""open-slide の作業場所の判定（`image_slide.py open-slide` と `slide.py export-open-slide` が共に使う）。"""
from __future__ import annotations

import json
import re
from pathlib import Path

from slidecore import browser as B

DECK_ID = re.compile(r"[A-Za-z0-9_-]+")


class Stop(Exception):
    """rc: 1=できなかった / 2=入力の誤り / 4=道具が足りない。"""

    def __init__(self, msg: str, rc: int = 2):
        super().__init__(msg)
        self.rc = rc


def check(path: str, deck_id: str) -> tuple[Path, Path, str]:
    """(作業場所の実パス, @open-slide/core の package.json, node)。設定は実行しない。"""
    if not DECK_ID.fullmatch(deck_id):
        raise Stop(f"デッキの ID は英数字と - と _ だけ: {deck_id!r}")
    root = Path(path).expanduser().resolve()
    try:
        if not (root / "package.json").is_file():        # 名前つきパイプは、読むだけで止まる
            raise OSError
        package = json.loads((root / "package.json").read_text(encoding="utf-8"))
        declared = {**(package.get("dependencies") or {}), **(package.get("devDependencies") or {})}
    except (OSError, ValueError, AttributeError, TypeError):
        raise Stop(f"open-slide の作業場所ではない（package.json が読めない）: {root}")
    if "@open-slide/core" not in declared or not (root / "open-slide.config.ts").is_file():
        raise Stop(f"open-slide の作業場所ではない（@open-slide/core の依存と open-slide.config.ts が要る）: {root}")
    core = next((q.resolve() for base in (root, *root.parents)
                 if (q := base / "node_modules" / "@open-slide" / "core" / "package.json").is_file()), None)
    if core is None:
        raise Stop(f"作業場所に @open-slide/core が入っていない（npm install を済ませる）: {root}", 4)
    node = B.node()[0]
    if not node:
        raise Stop("node が見つからない（Node を入れる。場所は HTML_SLIDE_NODE でも指せる）", 4)
    return root, core, node
