"""利用者が渡した JPEG が途中で切れていないかを、load() まで通して確かめる。ファイルは丸ごと読み込まず、Pillow の設定も変えない。"""
from __future__ import annotations

import sys


def user_problem(path) -> "str | None":
    """止める理由の 1 行か、None（通す）。JPEG でなければ見ない。検査できなかったときは、1 行出して通す。"""
    try:
        with open(path, "rb") as f:
            if f.read(2) != b"\xff\xd8":
                return None
        from PIL import Image
        with Image.open(path) as im:
            im.load()
    except Exception as e:
        if isinstance(e, OSError) and e.errno is None:       # Pillow が中身を読めなかった
            return f"画像が壊れている: {path.name}"
        print(f"警告: 画像を検査できなかった: {path.name}", file=sys.stderr, flush=True)
    return None
