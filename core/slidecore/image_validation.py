"""画像が壊れていないかを、開き直して load() まで通して確かめる。ファイルは丸ごと読み込まず、Pillow の設定も変えない。

結果は OK / BROKEN（壊れている）/ UNCHECKED（検査できなかった）の 3 つ。検査できなかったものを壊れと言わない。
利用者の絵と描き手の出力では扱いが違うので、方針は呼び出し側で決める（利用者の絵は user_problem）。

verify() だけでは、途中で切れた JPEG が通る。load() まで通すとほとんど見つかるが、終わりの印（EOI）だけが
欠けた JPEG は、全部の画素が復号できて load() も通ることがある。それは印を探して見つける（_jpeg_ends）。
"""
from __future__ import annotations

import sys
import warnings

from .oserrors import is_network_or_timeout

OK, BROKEN, UNCHECKED = "ok", "broken", "unchecked"
_SIGNATURES = (b"\xff\xd8", b"\x89PNG\r\n\x1a\n")        # JPEG・PNG
_warned: set = set()                                       # 同じ絵の警告は 1 回だけ
_CHUNK = 65536                                             # 終わりの印を探すときに、一度に読む量


def _no_pillow(e: BaseException) -> bool:
    return isinstance(e, ImportError) and (e.name or "").split(".")[0] == "PIL"


def _jpeg_ends(path) -> bool:
    """JPEG に終わりの印（FF D9）があるか。JPEG でなければ True。

    画像データの始まり（SOS）まではマーカーの長さでたどるので、EXIF の中のサムネイルの印は数えない。
    その後ろを探すので、終わりの印より後ろに余分があってもよい。たどり方は Pillow に合わせ、ごみと詰め物は読み飛ばす。
    SOS までたどれない形は、ここでは壊れと言わない（load() の結果に任せる）。
    """
    with open(path, "rb") as f:
        if f.read(2) != b"\xff\xd8":
            return True
        while True:
            b = f.read(1)
            if b == b"\xff":
                while b == b"\xff":
                    b = f.read(1)
                if b and b[0] not in (0x00, 0x01) and not 0xD0 <= b[0] <= 0xD9:      # 長さを持つマーカー
                    size = f.read(2)
                    f.seek(max(int.from_bytes(size, "big") - 2, 0), 1)
                    if b == b"\xda":
                        break
            if not b:
                return True
        tail = b""
        while chunk := f.read(_CHUNK):
            if b"\xff\xd9" in tail + chunk:
                return True
            tail = chunk[-1:]                            # 塊の境目をまたぐ印
    return False


def inspect(path) -> "tuple[str, BaseException | None]":
    """(結果, 失敗の例外)。絵は閉じてから戻る。"""
    try:
        from PIL import Image
        with Image.open(path) as im:
            im.verify()
        with Image.open(path) as im:
            im.load()
        if not _jpeg_ends(path):
            raise OSError("JPEG の終わりの印が無い")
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
