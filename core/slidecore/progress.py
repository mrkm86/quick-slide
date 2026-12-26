"""進み具合を 1 行の文で出す（そのまま読み上げられる文。CLI の `--progress` と画面が同じ文を使う）。

出すのは stderr に「進み: 」で始まる 1 行。stdout は結果だけに使う（`check --json` をそのまま読めるように）。
"""
from __future__ import annotations

import sys

MARK = "進み: "
on = False


def say(text: str) -> None:
    if on:
        print(MARK + text, file=sys.stderr, flush=True)


def pages(n: int, total: int, no: int, what: str) -> str:
    """n ページ目（全部で total ページ）をしている。total が 1 のときは、資料の中の番号 no で言う。"""
    return f"{no} ページ目を{what}" if total == 1 else f"{total} ページ中 {n} ページ目を{what}"
