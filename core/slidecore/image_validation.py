"""画像が壊れていないかを、開き直して load() まで通して確かめる。ファイルは丸ごと読み込まず、Pillow の設定も変えない。

結果は OK / BROKEN（壊れている）/ UNCHECKED（検査できなかった）の 3 つ。検査できなかったものを壊れと言わない。
利用者の絵と描き手の出力では扱いが違うので、方針は呼び出し側で決める（利用者の絵は user_problem）。

verify() だけでは、途中で切れた JPEG が通る。load() まで通すと見つかる。
"""
from __future__ import annotations

import sys
import warnings

from .oserrors import is_network_or_timeout

OK, BROKEN, UNCHECKED = "ok", "broken", "unchecked"
_SIGNATURES = (b"\xff\xd8", b"\x89PNG\r\n\x1a\n")        # JPEG・PNG
_warned: set = set()                                       # 同じ絵の警告は 1 回だけ


def _no_pillow(e: BaseException) -> bool:
    return isinstance(e, ImportError) and (e.name or "").split(".")[0] == "PIL"


def inspect(path) -> "tuple[str, BaseException | None]":
    """(結果, 失敗の例外)。絵は閉じてから戻る。"""
    try:
        from PIL import Image
        with Image.open(path) as im:
            im.verify()
        with Image.open(path) as im:
            im.load()
    except Exception as e:
        return classify(e), e
    return OK, None


def classify(e: BaseException) -> str:
    """読めなかった例外が、壊れている（BROKEN）のか、検査できなかった（UNCHECKED）のか。"""
    if isinstance(e, ImportError):          # Pillow やその部品を読み込めないのは、絵のせいではない
        return UNCHECKED
    # 上限: 画素数（DecompressionBombError）・メモリ・PNG の文字の量（ValueError）。壊れた絵では ValueError は出なかった
    if isinstance(e, (MemoryError, ValueError)) or type(e).__name__ == "DecompressionBombError":
        return UNCHECKED
    if isinstance(e, OSError) and (e.errno is not None or is_network_or_timeout(e)):
        return UNCHECKED
    return BROKEN


def why_unchecked(e: BaseException) -> str:
    if _no_pillow(e):
        return "Pillow が無い"
    if isinstance(e, ImportError):
        return "Pillow を読み込めない"
    if isinstance(e, OSError):
        return "読み出せない"
    return "大きすぎて読み切れない"


def user_problem(path, *, quiet: bool = False) -> "str | None":
    """利用者が渡した絵の検査。止める理由の 1 行か、None（通す）。

    壊れていると言うのは、先頭が JPEG か PNG の署名のときだけ。ほかは、今まで通っていた絵を止めない。
    通すときに検査できなかったら、標準エラーに 1 行出す（quiet は、この後で同じ絵を読んで必ず止める所）。
    """
    with warnings.catch_warnings():       # 上限に近い絵の Pillow の英語の警告は出さない
        warnings.filterwarnings("ignore", message="Image size ")
        state, error = inspect(path)
    if state == OK:
        return None
    if state == BROKEN:
        try:
            with open(path, "rb") as f:
                head = f.read(8)
        except OSError:
            head = b""
        if head.startswith(_SIGNATURES):
            return f"画像が壊れている: {path.name}"
        why = "中身が JPEG・PNG の形ではない"
    else:
        why = why_unchecked(error)
    key = str(path.resolve())
    if not quiet and key not in _warned:
        _warned.add(key)
        print(f"警告: 画像を検査できなかった（{why}）: {path.name}", file=sys.stderr, flush=True)
    return None
